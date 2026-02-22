"""
Gmail Personalized Outreach Dashboard
=======================================
A Flask web dashboard that:
  1. Lets you add/manage contacts from the browser (or load from contacts.json)
  2. Uses OpenAI to generate personalized email content based on company website
  3. Shows a preview dashboard to review/edit each email
  4. Only sends emails when you click "Send" after reviewing

Setup:
  1. Google Cloud: Enable Gmail API, create OAuth2 Desktop credentials,
     download as `credentials.json` in this folder
  2. Set your OpenAI API key in .env file:  OPENAI_API_KEY=sk-...
  3. Install dependencies:  pip install -r requirements.txt
  4. Run:  python send_emails.py
     - Opens a dashboard at http://localhost:5000
"""

import base64
import json
import os
from datetime import datetime
from email.mime.text import MIMEText

from dotenv import load_dotenv
load_dotenv()

import requests as http_requests
from bs4 import BeautifulSoup
from openai import OpenAI
from flask import Flask, render_template_string, request, jsonify

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------

CONTACTS_FILE = "contacts.json"
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"
SENT_LOG_FILE = "sent_emails.json"

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

CONFIG_FILE = "outreach_config.json"

DEFAULT_CONFIG = {
    "your_name": "Akash",
    "your_title": "",
    "who_you_are": "",
    "what_you_offer": "",
    "why_reaching_out": "",
    "call_to_action": "",
}


def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            saved = json.load(f)
        # Merge with defaults so new fields are always present
        return {**DEFAULT_CONFIG, **saved}
    return dict(DEFAULT_CONFIG)


def save_config(config):
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def build_outreach_context(config):
    """Build the outreach context string from config fields."""
    parts = []
    if config.get("who_you_are"):
        parts.append(f"Who we are: {config['who_you_are']}")
    if config.get("what_you_offer"):
        parts.append(f"What we offer: {config['what_you_offer']}")
    if config.get("why_reaching_out"):
        parts.append(f"Why we are reaching out: {config['why_reaching_out']}")
    if config.get("call_to_action"):
        parts.append(f"Call to action: {config['call_to_action']}")
    return "\n".join(parts) if parts else "No outreach context provided."

# ---------------------------------------------------------------------------
# WEBSITE SCRAPING
# ---------------------------------------------------------------------------


def scrape_website(url):
    """Fetch a company's website and extract readable text content for AI analysis."""
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        response = http_requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
            tag.decompose()
        text = soup.get_text(separator=" ", strip=True)
        return text[:4000]
    except Exception as e:
        print(f"  Warning: Could not scrape {url}: {e}")
        return ""


# ---------------------------------------------------------------------------
# AI EMAIL GENERATION
# ---------------------------------------------------------------------------


def generate_email_content(contact, website_text, client):
    """Use OpenAI to generate a personalized email subject and HTML body
    based on real-time scraped website content."""
    config = load_config()
    outreach_context = build_outreach_context(config)
    your_name = config.get("your_name", "")
    your_title = config.get("your_title", "")
    sign_off = your_name + ((' — ' + your_title) if your_title else '')

    prompt = f"""You are an expert cold email copywriter. Write a personalized outreach email
based on the following information.

OUTREACH CONTEXT (why we are reaching out):
{outreach_context}

RECIPIENT DETAILS:
- Name: {contact['name']}
- Company: {contact['company']}
- Website: {contact['website']}

LIVE WEBSITE CONTENT (scraped from their website right now):
{website_text if website_text else "Could not fetch website content. Use the company name and website URL to make reasonable inferences about what they do."}

INSTRUCTIONS:
- Write a short, compelling subject line (no more than 8 words)
- Write the email body in HTML format
- Reference something specific about their company to show you've done research
- Keep it concise (under 150 words)
- Be professional but conversational, not salesy
- End with a clear call to action
- Sign off as {sign_off}
- Do NOT include the subject in the body
- Do NOT wrap the HTML in ```html``` code blocks

Respond in this exact JSON format:
{{"subject": "Your subject line here", "body_html": "<html><body>your email here</body></html>"}}
"""

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
    )

    result = response.choices[0].message.content.strip()
    if result.startswith("```"):
        result = result.split("\n", 1)[1].rsplit("```", 1)[0]

    return json.loads(result)


# ---------------------------------------------------------------------------
# GMAIL
# ---------------------------------------------------------------------------


def authenticate_gmail():
    """Authenticate with Google and return a Gmail API service object."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                print(f"ERROR: '{CREDENTIALS_FILE}' not found.")
                raise SystemExit(1)
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as token_file:
            token_file.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def send_email(service, to_email, subject, html_body):
    """Send a single HTML email via Gmail API."""
    message = MIMEText(html_body, "html")
    message["to"] = to_email
    message["subject"] = subject
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    sent = service.users().messages().send(userId="me", body={"raw": raw}).execute()
    return sent.get("id")


# ---------------------------------------------------------------------------
# LOGGING
# ---------------------------------------------------------------------------


def load_sent_log():
    if os.path.exists(SENT_LOG_FILE):
        with open(SENT_LOG_FILE, "r") as f:
            return json.load(f)
    return []


def save_sent_log(log):
    with open(SENT_LOG_FILE, "w") as f:
        json.dump(log, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# CONTACTS
# ---------------------------------------------------------------------------


def load_contacts(filepath):
    if not os.path.exists(filepath):
        return []
    with open(filepath, "r") as f:
        contacts = json.load(f)
    for i, contact in enumerate(contacts):
        if "email" not in contact:
            raise ValueError(f"Contact at index {i} is missing 'email' field")
        contact.setdefault("name", "there")
        contact.setdefault("company", "your company")
        contact.setdefault("website", "")
    return contacts


def save_contacts(filepath, contacts):
    with open(filepath, "w") as f:
        json.dump(contacts, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# FLASK DASHBOARD
# ---------------------------------------------------------------------------

DASHBOARD_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Email Outreach Dashboard</title>
  <style>
    * { margin: 0; padding: 0; box-sizing: border-box; }
    body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0f172a; color: #e2e8f0; min-height: 100vh; }

    /* --- Tabs --- */
    .tab-bar { background: #1e293b; border-bottom: 1px solid #334155; display: flex; }
    .tab { padding: 14px 28px; font-size: 14px; font-weight: 500; color: #94a3b8; cursor: pointer; border-bottom: 2px solid transparent; transition: all 0.15s; }
    .tab:hover { color: #e2e8f0; }
    .tab.active { color: #3b82f6; border-bottom-color: #3b82f6; }
    .tab-content { display: none; }
    .tab-content.active { display: block; }

    /* --- Header --- */
    .header { background: #1e293b; border-bottom: 1px solid #334155; padding: 20px 32px; display: flex; align-items: center; justify-content: space-between; }
    .header h1 { font-size: 22px; font-weight: 600; color: #f8fafc; }
    .header .stats { display: flex; gap: 16px; align-items: center; }
    .stat-badge { background: #334155; padding: 6px 14px; border-radius: 20px; font-size: 13px; }
    .stat-badge.sent { background: #065f46; color: #6ee7b7; }
    .stat-badge.pending { background: #1e3a5f; color: #7dd3fc; }
    .stat-badge.failed { background: #7f1d1d; color: #fca5a5; }

    /* --- Buttons --- */
    .btn { padding: 8px 20px; border-radius: 8px; border: none; font-size: 14px; font-weight: 500; cursor: pointer; transition: all 0.15s; display: inline-flex; align-items: center; gap: 6px; }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; }
    .btn-primary { background: #3b82f6; color: white; }
    .btn-primary:hover:not(:disabled) { background: #2563eb; }
    .btn-success { background: #059669; color: white; }
    .btn-success:hover:not(:disabled) { background: #047857; }
    .btn-danger { background: #dc2626; color: white; }
    .btn-danger:hover:not(:disabled) { background: #b91c1c; }
    .btn-outline { background: transparent; border: 1px solid #475569; color: #94a3b8; }
    .btn-outline:hover:not(:disabled) { border-color: #64748b; color: #e2e8f0; }
    .btn-sm { padding: 5px 12px; font-size: 12px; }

    /* --- Toolbar --- */
    .toolbar { background: #1e293b; border-bottom: 1px solid #334155; padding: 14px 32px; display: flex; gap: 12px; align-items: center; }
    .toolbar .spacer { flex: 1; }
    .toolbar .select-all-wrap { display: flex; align-items: center; gap: 8px; font-size: 13px; color: #94a3b8; }

    .container { padding: 24px 32px; }

    /* --- Contacts Tab --- */
    .contacts-section { max-width: 900px; margin: 0 auto; }
    .contacts-section h2 { font-size: 18px; margin-bottom: 16px; color: #f1f5f9; }

    .add-form { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 20px; margin-bottom: 24px; }
    .add-form h3 { font-size: 15px; margin-bottom: 14px; color: #f1f5f9; }
    .form-row { display: flex; gap: 12px; margin-bottom: 12px; flex-wrap: wrap; }
    .form-field { flex: 1; min-width: 180px; }
    .form-field label { display: block; font-size: 11px; color: #64748b; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 4px; }
    .form-field input { width: 100%; background: #0f172a; border: 1px solid #334155; border-radius: 6px; padding: 9px 12px; color: #f1f5f9; font-size: 14px; }
    .form-field input:focus { outline: none; border-color: #3b82f6; }
    .form-field input::placeholder { color: #475569; }
    .form-actions { display: flex; gap: 8px; margin-top: 4px; }

    .bulk-paste { margin-bottom: 24px; }
    .bulk-paste textarea { width: 100%; background: #0f172a; border: 1px solid #334155; border-radius: 6px; padding: 12px; color: #f1f5f9; font-size: 13px; font-family: 'SF Mono', 'Fira Code', monospace; min-height: 120px; resize: vertical; }
    .bulk-paste textarea:focus { outline: none; border-color: #3b82f6; }
    .bulk-paste textarea::placeholder { color: #475569; }
    .bulk-paste .hint { font-size: 12px; color: #64748b; margin-top: 6px; }

    .contacts-table { width: 100%; border-collapse: collapse; }
    .contacts-table th { text-align: left; font-size: 11px; color: #64748b; text-transform: uppercase; letter-spacing: 0.05em; padding: 8px 12px; border-bottom: 1px solid #334155; }
    .contacts-table td { padding: 10px 12px; border-bottom: 1px solid #1e293b; font-size: 14px; }
    .contacts-table tr:hover td { background: #1e293b; }
    .contacts-table .actions { white-space: nowrap; }

    .contact-count { font-size: 13px; color: #64748b; margin-bottom: 12px; }

    /* --- Email Cards --- */
    .email-card { background: #1e293b; border: 1px solid #334155; border-radius: 12px; margin-bottom: 16px; overflow: hidden; transition: border-color 0.15s; }
    .email-card:hover { border-color: #475569; }
    .email-card.sent { border-color: #059669; opacity: 0.7; }

    .card-header { display: flex; align-items: center; padding: 16px 20px; gap: 14px; border-bottom: 1px solid #334155; }
    .card-header input[type="checkbox"] { width: 18px; height: 18px; accent-color: #3b82f6; cursor: pointer; }
    .card-recipient { flex: 1; }
    .card-recipient .name { font-weight: 600; font-size: 15px; color: #f1f5f9; }
    .card-recipient .meta { font-size: 12px; color: #64748b; margin-top: 2px; }
    .card-recipient .meta a { color: #60a5fa; text-decoration: none; }
    .card-status { font-size: 12px; padding: 3px 10px; border-radius: 12px; font-weight: 500; }
    .card-status.pending { background: #1e3a5f; color: #7dd3fc; }
    .card-status.sent { background: #065f46; color: #6ee7b7; }
    .card-status.failed { background: #7f1d1d; color: #fca5a5; }
    .card-status.generating { background: #713f12; color: #fde68a; }

    .card-body { padding: 16px 20px; }
    .subject-row { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
    .subject-label { font-size: 12px; color: #64748b; font-weight: 500; text-transform: uppercase; letter-spacing: 0.05em; white-space: nowrap; }
    .subject-input { flex: 1; background: #0f172a; border: 1px solid #334155; border-radius: 6px; padding: 8px 12px; color: #f1f5f9; font-size: 14px; }
    .subject-input:focus { outline: none; border-color: #3b82f6; }

    .preview-toggle { display: flex; gap: 0; margin-bottom: 12px; }
    .preview-toggle button { padding: 6px 16px; font-size: 12px; border: 1px solid #334155; background: transparent; color: #94a3b8; cursor: pointer; }
    .preview-toggle button:first-child { border-radius: 6px 0 0 6px; }
    .preview-toggle button:last-child { border-radius: 0 6px 6px 0; border-left: none; }
    .preview-toggle button.active { background: #334155; color: #f1f5f9; }

    .body-editor { width: 100%; min-height: 200px; background: #ffffff; border: 1px solid #334155; border-radius: 6px; padding: 16px; color: #1e293b; font-size: 14px; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; resize: vertical; overflow-y: auto; }
    .body-editor:focus { outline: none; border-color: #3b82f6; }
    .body-editor p { margin-bottom: 8px; }
    .body-editor a { color: #2563eb; }

    .card-actions { padding: 12px 20px; border-top: 1px solid #334155; display: flex; gap: 8px; justify-content: flex-end; }

    /* --- Overlays --- */
    .loading-overlay { position: fixed; inset: 0; background: rgba(15,23,42,0.85); display: flex; flex-direction: column; align-items: center; justify-content: center; z-index: 1000; }
    .loading-overlay h2 { color: #f1f5f9; margin-bottom: 8px; }
    .loading-overlay p { color: #94a3b8; font-size: 14px; }
    .spinner { width: 48px; height: 48px; border: 4px solid #334155; border-top-color: #3b82f6; border-radius: 50%; animation: spin 0.8s linear infinite; margin-bottom: 16px; }
    @keyframes spin { to { transform: rotate(360deg); } }

    .toast { position: fixed; bottom: 24px; right: 24px; background: #065f46; color: #6ee7b7; padding: 12px 20px; border-radius: 8px; font-size: 14px; z-index: 1001; animation: slideUp 0.3s ease; }
    .toast.error { background: #7f1d1d; color: #fca5a5; }
    @keyframes slideUp { from { transform: translateY(20px); opacity: 0; } to { transform: translateY(0); opacity: 1; } }

    .empty-state { text-align: center; padding: 60px 20px; color: #64748b; }
    .empty-state h2 { color: #94a3b8; margin-bottom: 8px; }
  </style>
</head>
<body>

<!-- Tab Bar -->
<div class="tab-bar">
  <div class="tab active" onclick="switchTab('contacts')">Contacts</div>
  <div class="tab" onclick="switchTab('emails')">Review & Send</div>
</div>

<!-- ===================== CONTACTS TAB ===================== -->
<div class="tab-content active" id="tab-contacts">
  <div class="container">
    <div class="contacts-section">

      <!-- Outreach Context -->
      <div class="add-form" id="context-form">
        <h3>Outreach Context</h3>
        <p style="font-size:13px;color:#64748b;margin-bottom:14px;">Tell the AI about your service/product so it can write personalized emails on your behalf.</p>
        <div class="form-row">
          <div class="form-field">
            <label>Your Name *</label>
            <input type="text" id="ctx-name" placeholder="Akash">
          </div>
          <div class="form-field">
            <label>Your Title / Company</label>
            <input type="text" id="ctx-title" placeholder="Founder at AutoScale AI">
          </div>
        </div>
        <div class="form-row">
          <div class="form-field" style="flex:2;">
            <label>Who You Are *</label>
            <input type="text" id="ctx-who" placeholder="e.g., We are AutoScale AI, a 10-person startup based in Bangalore">
          </div>
        </div>
        <div class="form-row">
          <div class="form-field" style="flex:2;">
            <label>What You Offer *</label>
            <textarea id="ctx-offer" rows="2" style="width:100%;background:#0f172a;border:1px solid #334155;border-radius:6px;padding:9px 12px;color:#f1f5f9;font-size:14px;resize:vertical;" placeholder="e.g., We build custom AI automation tools that help e-commerce companies reduce manual work by 60%"></textarea>
          </div>
        </div>
        <div class="form-row">
          <div class="form-field" style="flex:2;">
            <label>Why You're Reaching Out *</label>
            <textarea id="ctx-why" rows="2" style="width:100%;background:#0f172a;border:1px solid #334155;border-radius:6px;padding:9px 12px;color:#f1f5f9;font-size:14px;resize:vertical;" placeholder="e.g., We noticed their company could benefit from automating customer support and inventory management"></textarea>
          </div>
        </div>
        <div class="form-row">
          <div class="form-field" style="flex:2;">
            <label>Call to Action *</label>
            <input type="text" id="ctx-cta" placeholder="e.g., Would you be open to a 15-minute call this week to discuss?">
          </div>
        </div>
        <div class="form-actions">
          <button class="btn btn-success" onclick="saveContext()">Save Context</button>
          <span id="ctx-status" style="font-size:13px;color:#6ee7b7;margin-left:8px;display:none;">Saved!</span>
        </div>
      </div>

      <h2>Manage Contacts</h2>

      <!-- Single Add Form -->
      <div class="add-form">
        <h3>Add Contact</h3>
        <div class="form-row">
          <div class="form-field">
            <label>Name *</label>
            <input type="text" id="inp-name" placeholder="John Doe">
          </div>
          <div class="form-field">
            <label>Email *</label>
            <input type="email" id="inp-email" placeholder="john@company.com">
          </div>
        </div>
        <div class="form-row">
          <div class="form-field">
            <label>Company *</label>
            <input type="text" id="inp-company" placeholder="Acme Inc">
          </div>
          <div class="form-field">
            <label>Website</label>
            <input type="url" id="inp-website" placeholder="https://acme.com">
          </div>
        </div>
        <div class="form-actions">
          <button class="btn btn-primary" onclick="addContact()">Add Contact</button>
        </div>
      </div>

      <!-- Bulk Paste -->
      <div class="add-form bulk-paste">
        <h3>Bulk Add (Paste Multiple)</h3>
        <textarea id="bulk-input" placeholder="Paste contacts, one per line. Format:&#10;Name, Email, Company, Website&#10;&#10;Example:&#10;Alice Smith, alice@startup.io, StartupIO, https://startup.io&#10;Bob Lee, bob@techcorp.com, TechCorp, https://techcorp.com"></textarea>
        <div class="hint">Format: Name, Email, Company, Website (one contact per line). Website is optional.</div>
        <div class="form-actions" style="margin-top:10px;">
          <button class="btn btn-primary" onclick="bulkAdd()">Add All</button>
        </div>
      </div>

      <!-- Contacts List -->
      <div class="contact-count" id="contact-count">0 contacts</div>
      <table class="contacts-table">
        <thead>
          <tr>
            <th>Name</th>
            <th>Email</th>
            <th>Company</th>
            <th>Website</th>
            <th></th>
          </tr>
        </thead>
        <tbody id="contacts-body"></tbody>
      </table>

      <div style="margin-top:24px; display:flex; gap:12px;">
        <button class="btn btn-success" onclick="generateAndSwitch()">Generate Emails & Review</button>
        <button class="btn btn-danger btn-sm" onclick="clearAllContacts()">Clear All</button>
      </div>

    </div>
  </div>
</div>

<!-- ===================== EMAILS TAB ===================== -->
<div class="tab-content" id="tab-emails">

  <div class="header">
    <h1>Review Emails</h1>
    <div class="stats">
      <span class="stat-badge pending" id="stat-pending">0 Pending</span>
      <span class="stat-badge sent" id="stat-sent">0 Sent</span>
      <span class="stat-badge failed" id="stat-failed">0 Failed</span>
    </div>
  </div>

  <div class="toolbar">
    <div class="select-all-wrap">
      <input type="checkbox" id="select-all" onchange="toggleSelectAll()">
      <label for="select-all">Select all</label>
    </div>
    <div class="spacer"></div>
    <button class="btn btn-outline" onclick="regenerateSelected()">Regenerate Selected</button>
    <button class="btn btn-success" onclick="sendSelected()">Send Selected</button>
    <button class="btn btn-primary" onclick="sendAll()">Send All</button>
  </div>

  <div class="container" id="email-list">
    <div class="empty-state">
      <h2>No emails generated yet</h2>
      <p>Go to the Contacts tab, add your contacts, and click "Generate Emails & Review"</p>
    </div>
  </div>
</div>

<!-- Loading Overlay -->
<div class="loading-overlay" id="loading" style="display:none;">
  <div class="spinner"></div>
  <h2 id="loading-title">Loading...</h2>
  <p id="loading-text"></p>
</div>

<script>
let contacts = [];
let emails = [];

// =================== TAB SWITCHING ===================

function switchTab(tab) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
  document.querySelector('.tab-content#tab-' + tab).classList.add('active');
  document.querySelectorAll('.tab')[tab === 'contacts' ? 0 : 1].classList.add('active');
}

// =================== CONTACTS MANAGEMENT ===================

async function loadContacts() {
  try {
    const res = await fetch("/api/contacts");
    contacts = await res.json();
    renderContacts();
  } catch (e) {}
}

function renderContacts() {
  const tbody = document.getElementById("contacts-body");
  const count = document.getElementById("contact-count");
  count.textContent = contacts.length + " contact" + (contacts.length !== 1 ? "s" : "");

  if (contacts.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#64748b;padding:32px;">No contacts yet. Add some above.</td></tr>';
    return;
  }

  tbody.innerHTML = contacts.map((c, i) => `
    <tr>
      <td>${esc(c.name)}</td>
      <td>${esc(c.email)}</td>
      <td>${esc(c.company)}</td>
      <td>${c.website ? '<a href="' + esc(c.website) + '" target="_blank" style="color:#60a5fa;text-decoration:none;">' + esc(c.website) + '</a>' : '<span style="color:#475569;">—</span>'}</td>
      <td class="actions"><button class="btn btn-danger btn-sm" onclick="removeContact(${i})">Remove</button></td>
    </tr>
  `).join("");
}

async function addContact() {
  const name = document.getElementById("inp-name").value.trim();
  const email = document.getElementById("inp-email").value.trim();
  const company = document.getElementById("inp-company").value.trim();
  const website = document.getElementById("inp-website").value.trim();

  if (!name || !email || !company) {
    showToast("Name, Email, and Company are required", true);
    return;
  }

  try {
    const res = await fetch("/api/contacts", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ contacts: [{ name, email, company, website }] })
    });
    contacts = await res.json();
    renderContacts();

    // Clear inputs
    document.getElementById("inp-name").value = "";
    document.getElementById("inp-email").value = "";
    document.getElementById("inp-company").value = "";
    document.getElementById("inp-website").value = "";

    showToast("Contact added!");
  } catch (e) {
    showToast("Error adding contact: " + e.message, true);
  }
}

async function bulkAdd() {
  const raw = document.getElementById("bulk-input").value.trim();
  if (!raw) { showToast("Paste some contacts first", true); return; }

  const lines = raw.split("\\n").filter(l => l.trim());
  const newContacts = [];

  for (const line of lines) {
    const parts = line.split(",").map(s => s.trim());
    if (parts.length < 3) {
      showToast("Invalid line (need at least Name, Email, Company): " + line, true);
      return;
    }
    newContacts.push({
      name: parts[0],
      email: parts[1],
      company: parts[2],
      website: parts[3] || ""
    });
  }

  try {
    const res = await fetch("/api/contacts", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ contacts: newContacts })
    });
    contacts = await res.json();
    renderContacts();
    document.getElementById("bulk-input").value = "";
    showToast(newContacts.length + " contact(s) added!");
  } catch (e) {
    showToast("Error: " + e.message, true);
  }
}

async function removeContact(index) {
  try {
    const res = await fetch("/api/contacts/" + index, { method: "DELETE" });
    contacts = await res.json();
    renderContacts();
    showToast("Contact removed");
  } catch (e) {
    showToast("Error: " + e.message, true);
  }
}

async function clearAllContacts() {
  if (!confirm("Remove all contacts?")) return;
  try {
    const res = await fetch("/api/contacts/all", { method: "DELETE" });
    contacts = await res.json();
    renderContacts();
    showToast("All contacts cleared");
  } catch (e) {
    showToast("Error: " + e.message, true);
  }
}

// =================== GENERATE & SWITCH ===================

async function generateAndSwitch() {
  if (contacts.length === 0) { showToast("Add some contacts first", true); return; }

  showLoading("Generating emails...", "Using AI to create personalized content for " + contacts.length + " contact(s)");
  try {
    const res = await fetch("/api/generate", { method: "POST" });
    emails = await res.json();
    renderEmails();
    switchTab("emails");
  } catch (e) {
    showToast("Failed to generate emails: " + e.message, true);
  }
  hideLoading();
}

// =================== EMAIL REVIEW ===================

function renderEmails() {
  const list = document.getElementById("email-list");

  if (emails.length === 0) {
    list.innerHTML = '<div class="empty-state"><h2>No emails generated yet</h2><p>Go to the Contacts tab, add your contacts, and click "Generate Emails & Review"</p></div>';
    return;
  }

  list.innerHTML = emails.map((em, i) => `
    <div class="email-card ${em.status === 'sent' ? 'sent' : ''}" id="card-${i}">
      <div class="card-header">
        <input type="checkbox" data-index="${i}" class="email-check" ${em.status === 'sent' ? 'disabled' : ''}>
        <div class="card-recipient">
          <div class="name">${esc(em.name)} — ${esc(em.company)}</div>
          <div class="meta">${esc(em.email)}${em.website ? ' &middot; <a href="' + esc(em.website) + '" target="_blank">' + esc(em.website) + '</a>' : ''}</div>
        </div>
        <span class="card-status ${em.status}">${em.status}</span>
      </div>
      <div class="card-body">
        <div class="subject-row">
          <span class="subject-label">Subject</span>
          <input class="subject-input" value="${esc(em.subject)}" onchange="updateSubject(${i}, this.value)" ${em.status === 'sent' ? 'disabled' : ''}>
        </div>
        <div class="preview-toggle">
          <button class="active" onclick="showView(${i}, 'preview', this)">Preview</button>
          <button onclick="showView(${i}, 'edit', this)">Edit Text</button>
        </div>
        <div id="view-${i}">
          <iframe id="iframe-${i}" srcdoc="${esc(em.body_html)}" style="width:100%;border:none;min-height:200px;background:white;border-radius:6px;"></iframe>
        </div>
      </div>
      <div class="card-actions">
        ${em.status !== 'sent' ? `
          <button class="btn btn-outline btn-sm" onclick="regenerateOne(${i})">Regenerate</button>
          <button class="btn btn-success btn-sm" onclick="sendOne(${i})">Send This</button>
        ` : '<span style="color:#6ee7b7;font-size:13px;">Sent</span>'}
      </div>
    </div>
  `).join("");

  updateStats();
}

function showView(index, mode, btn) {
  const container = document.getElementById("view-" + index);
  const toggle = btn.parentElement;
  toggle.querySelectorAll("button").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");

  if (mode === "edit") {
    container.innerHTML = '<div class="body-editor" contenteditable="true" oninput="updateBody(' + index + ', this.innerHTML)">' + emails[index].body_html + '</div>';
  } else {
    container.innerHTML = '<iframe style="width:100%;border:none;min-height:200px;background:white;border-radius:6px;" srcdoc="' + esc(emails[index].body_html) + '"></iframe>';
  }
}

function updateSubject(i, val) { emails[i].subject = val; }
function updateBody(i, val) { emails[i].body_html = val; }

function esc(str) {
  if (!str) return "";
  return str.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

function toggleSelectAll() {
  const checked = document.getElementById("select-all").checked;
  document.querySelectorAll(".email-check:not(:disabled)").forEach(cb => cb.checked = checked);
}

function getSelected() {
  return [...document.querySelectorAll(".email-check:checked")].map(cb => parseInt(cb.dataset.index));
}

async function sendOne(i) {
  const em = emails[i];
  if (em.status === "sent") return;
  const card = document.getElementById("card-" + i);
  card.querySelector(".card-status").textContent = "sending...";
  card.querySelector(".card-status").className = "card-status generating";

  try {
    const res = await fetch("/api/send", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ index: i, subject: em.subject, body_html: em.body_html })
    });
    const data = await res.json();
    if (data.success) { emails[i].status = "sent"; showToast("Sent to " + em.email); }
    else { emails[i].status = "failed"; showToast("Failed: " + data.error, true); }
  } catch (e) { emails[i].status = "failed"; showToast("Error: " + e.message, true); }
  renderEmails();
}

async function sendSelected() {
  const indices = getSelected();
  if (indices.length === 0) { showToast("No emails selected", true); return; }
  if (!confirm("Send " + indices.length + " email(s)?")) return;
  showLoading("Sending emails...", "0 / " + indices.length + " sent");
  let sentCount = 0;
  for (const i of indices) {
    if (emails[i].status === "sent") continue;
    try {
      const res = await fetch("/api/send", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ index: i, subject: emails[i].subject, body_html: emails[i].body_html }) });
      const data = await res.json();
      emails[i].status = data.success ? "sent" : "failed";
      if (data.success) sentCount++;
    } catch (e) { emails[i].status = "failed"; }
    document.getElementById("loading-text").textContent = sentCount + " / " + indices.length + " sent";
  }
  hideLoading(); renderEmails(); showToast("Done! " + sentCount + " email(s) sent.");
}

async function sendAll() {
  const unsent = [];
  emails.forEach((e, i) => { if (e.status !== "sent") unsent.push(i); });
  if (unsent.length === 0) { showToast("All emails already sent!", true); return; }
  if (!confirm("Send all " + unsent.length + " pending email(s)?")) return;
  showLoading("Sending all emails...", "0 / " + unsent.length + " sent");
  let sentCount = 0;
  for (const i of unsent) {
    try {
      const res = await fetch("/api/send", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ index: i, subject: emails[i].subject, body_html: emails[i].body_html }) });
      const data = await res.json();
      emails[i].status = data.success ? "sent" : "failed";
      if (data.success) sentCount++;
    } catch (e) { emails[i].status = "failed"; }
    document.getElementById("loading-text").textContent = sentCount + " / " + unsent.length + " sent";
  }
  hideLoading(); renderEmails(); showToast("Done! " + sentCount + " email(s) sent.");
}

async function regenerateOne(i) {
  showLoading("Regenerating email...", "Creating new content for " + emails[i].company);
  try {
    const res = await fetch("/api/regenerate", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ index: i }) });
    const data = await res.json();
    if (data.subject) { emails[i].subject = data.subject; emails[i].body_html = data.body_html; emails[i].status = "pending"; showToast("Regenerated!"); }
    else { showToast("Failed: " + (data.error || "Unknown error"), true); }
  } catch (e) { showToast("Error: " + e.message, true); }
  hideLoading(); renderEmails();
}

async function regenerateSelected() {
  const indices = getSelected();
  if (indices.length === 0) { showToast("No emails selected", true); return; }
  showLoading("Regenerating emails...", "0 / " + indices.length + " done");
  let done = 0;
  for (const i of indices) {
    try {
      const res = await fetch("/api/regenerate", { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ index: i }) });
      const data = await res.json();
      if (data.subject) { emails[i].subject = data.subject; emails[i].body_html = data.body_html; emails[i].status = "pending"; }
    } catch (e) {}
    done++;
    document.getElementById("loading-text").textContent = done + " / " + indices.length + " done";
  }
  hideLoading(); renderEmails(); showToast("Regenerated " + indices.length + " email(s).");
}

function updateStats() {
  const p = emails.filter(e => e.status === "pending").length;
  const s = emails.filter(e => e.status === "sent").length;
  const f = emails.filter(e => e.status === "failed").length;
  document.getElementById("stat-pending").textContent = p + " Pending";
  document.getElementById("stat-sent").textContent = s + " Sent";
  document.getElementById("stat-failed").textContent = f + " Failed";
}

// =================== UTILITIES ===================

function showLoading(title, text) {
  document.getElementById("loading-title").textContent = title;
  document.getElementById("loading-text").textContent = text;
  document.getElementById("loading").style.display = "flex";
}
function hideLoading() { document.getElementById("loading").style.display = "none"; }

function showToast(msg, isError) {
  const t = document.createElement("div");
  t.className = "toast" + (isError ? " error" : "");
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 3500);
}

// =================== OUTREACH CONTEXT ===================

async function loadContext() {
  try {
    const res = await fetch("/api/config");
    const config = await res.json();
    document.getElementById("ctx-name").value = config.your_name || "";
    document.getElementById("ctx-title").value = config.your_title || "";
    document.getElementById("ctx-who").value = config.who_you_are || "";
    document.getElementById("ctx-offer").value = config.what_you_offer || "";
    document.getElementById("ctx-why").value = config.why_reaching_out || "";
    document.getElementById("ctx-cta").value = config.call_to_action || "";
  } catch (e) {}
}

async function saveContext() {
  const config = {
    your_name: document.getElementById("ctx-name").value.trim(),
    your_title: document.getElementById("ctx-title").value.trim(),
    who_you_are: document.getElementById("ctx-who").value.trim(),
    what_you_offer: document.getElementById("ctx-offer").value.trim(),
    why_reaching_out: document.getElementById("ctx-why").value.trim(),
    call_to_action: document.getElementById("ctx-cta").value.trim(),
  };

  if (!config.your_name || !config.who_you_are || !config.what_you_offer) {
    showToast("Please fill in at least Your Name, Who You Are, and What You Offer", true);
    return;
  }

  try {
    await fetch("/api/config", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(config)
    });
    const badge = document.getElementById("ctx-status");
    badge.style.display = "inline";
    setTimeout(() => badge.style.display = "none", 2500);
    showToast("Outreach context saved!");
  } catch (e) {
    showToast("Error saving context: " + e.message, true);
  }
}

// Init
loadContext();
loadContacts();
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# FLASK APP
# ---------------------------------------------------------------------------

app = Flask(__name__)

generated_emails = []
gmail_service = None
openai_client = None


@app.route("/")
def dashboard():
    return render_template_string(DASHBOARD_HTML)


# ---- Config API ----

@app.route("/api/config", methods=["GET"])
def api_get_config():
    """Return current outreach config."""
    return jsonify(load_config())


@app.route("/api/config", methods=["POST"])
def api_save_config():
    """Save outreach config."""
    config = request.json
    save_config(config)
    return jsonify(config)


# ---- Contacts API ----

@app.route("/api/contacts", methods=["GET"])
def api_get_contacts():
    """Return current contacts list."""
    contacts = load_contacts(CONTACTS_FILE)
    return jsonify(contacts)


@app.route("/api/contacts", methods=["POST"])
def api_add_contacts():
    """Add one or more contacts."""
    data = request.json
    new_contacts = data.get("contacts", [])
    contacts = load_contacts(CONTACTS_FILE)
    for c in new_contacts:
        contacts.append({
            "name": c.get("name", "").strip(),
            "email": c.get("email", "").strip(),
            "company": c.get("company", "").strip(),
            "website": c.get("website", "").strip(),
        })
    save_contacts(CONTACTS_FILE, contacts)
    return jsonify(contacts)


@app.route("/api/contacts/<int:index>", methods=["DELETE"])
def api_delete_contact(index):
    """Remove a single contact by index."""
    contacts = load_contacts(CONTACTS_FILE)
    if 0 <= index < len(contacts):
        contacts.pop(index)
        save_contacts(CONTACTS_FILE, contacts)
    return jsonify(contacts)


@app.route("/api/contacts/all", methods=["DELETE"])
def api_clear_contacts():
    """Remove all contacts."""
    save_contacts(CONTACTS_FILE, [])
    return jsonify([])


# ---- Email Generation API ----

@app.route("/api/generate", methods=["POST"])
def api_generate():
    """Generate personalized emails for all contacts."""
    global generated_emails
    contacts = load_contacts(CONTACTS_FILE)
    generated_emails = []

    for i, contact in enumerate(contacts):
        print(f"[{i+1}/{len(contacts)}] Processing {contact['name']} at {contact['company']}...")

        website_text = ""
        if contact.get("website"):
            print(f"  Scraping {contact['website']}...")
            website_text = scrape_website(contact["website"])

        try:
            print(f"  Generating personalized email...")
            content = generate_email_content(contact, website_text, openai_client)
            generated_emails.append({
                "name": contact["name"],
                "email": contact["email"],
                "company": contact["company"],
                "website": contact.get("website", ""),
                "subject": content["subject"],
                "body_html": content["body_html"],
                "status": "pending",
            })
            print(f"  Done: {content['subject']}")
        except Exception as e:
            print(f"  FAILED: {e}")
            generated_emails.append({
                "name": contact["name"],
                "email": contact["email"],
                "company": contact["company"],
                "website": contact.get("website", ""),
                "subject": f"[Generation failed: {e}]",
                "body_html": "<p>Failed to generate email content. Click Regenerate to try again.</p>",
                "status": "failed",
            })

    return jsonify(generated_emails)


@app.route("/api/regenerate", methods=["POST"])
def api_regenerate():
    """Regenerate email content for a specific contact."""
    data = request.json
    index = data["index"]
    em = generated_emails[index]

    contact = {"name": em["name"], "email": em["email"], "company": em["company"], "website": em["website"]}

    website_text = ""
    if contact.get("website"):
        website_text = scrape_website(contact["website"])

    try:
        content = generate_email_content(contact, website_text, openai_client)
        generated_emails[index]["subject"] = content["subject"]
        generated_emails[index]["body_html"] = content["body_html"]
        generated_emails[index]["status"] = "pending"
        return jsonify(content)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/send", methods=["POST"])
def api_send():
    """Send a single email after user approval."""
    data = request.json
    index = data["index"]
    subject = data["subject"]
    body_html = data["body_html"]
    em = generated_emails[index]

    try:
        msg_id = send_email(gmail_service, em["email"], subject, body_html)
        generated_emails[index]["status"] = "sent"
        generated_emails[index]["subject"] = subject
        generated_emails[index]["body_html"] = body_html

        sent_log = load_sent_log()
        sent_log.append({
            "timestamp": datetime.now().isoformat(),
            "message_id": msg_id,
            "recipient": {
                "name": em["name"],
                "email": em["email"],
                "company": em["company"],
                "website": em["website"],
            },
            "subject": subject,
            "body_html": body_html,
            "status": "sent",
        })
        save_sent_log(sent_log)

        return jsonify({"success": True, "message_id": msg_id})
    except Exception as e:
        generated_emails[index]["status"] = "failed"

        sent_log = load_sent_log()
        sent_log.append({
            "timestamp": datetime.now().isoformat(),
            "message_id": None,
            "recipient": {
                "name": em["name"],
                "email": em["email"],
                "company": em["company"],
                "website": em["website"],
            },
            "subject": subject,
            "body_html": body_html,
            "status": f"failed: {e}",
        })
        save_sent_log(sent_log)

        return jsonify({"success": False, "error": str(e)})


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------


def main():
    global gmail_service, openai_client

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("ERROR: OPENAI_API_KEY environment variable not set.")
        print("Run:  export OPENAI_API_KEY='sk-...'")
        raise SystemExit(1)

    config = load_config()
    if not config.get("what_you_offer"):
        print("NOTE: Outreach context not configured yet.")
        print("You can set it in the dashboard UI under the Contacts tab.\n")

    openai_client = OpenAI(api_key=api_key)
    gmail_service = authenticate_gmail()
    print("Authenticated with Gmail successfully.\n")

    print("=" * 50)
    print("  Dashboard running at: http://localhost:5000")
    print("  Open this URL in your browser")
    print("=" * 50)
    app.run(debug=False, port=5000)


if __name__ == "__main__":
    main()
