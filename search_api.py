"""
YC Founders Semantic Search API
================================
FastAPI app that takes a search query, generates an embedding via OpenAI,
and runs cosine similarity search against Supabase pgvector embeddings.

Usage:
  uvicorn search_api:app --port 8000 --reload
"""

import os
import json
import smtplib
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from openai import OpenAI
from supabase import create_client
import httpx
import requests
from bs4 import BeautifulSoup

load_dotenv()

app = FastAPI(title="YC Founders Search")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174"],
    allow_methods=["*"],
    allow_headers=["*"],
)

openai_client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])

# Create Supabase client
supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_KEY"]
)

# Increase timeout for RPC calls to 60 seconds
if hasattr(supabase.postgrest, '_client'):
    supabase.postgrest._client._timeout = httpx.Timeout(60.0)

EMBEDDING_MODEL = "text-embedding-3-small"
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")
FROM_EMAIL = os.environ.get("FROM_EMAIL")


def is_valid_email(email: str) -> bool:
    """Validate email address format."""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None


class SearchRequest(BaseModel):
    query: str
    limit: int = 20


class SendEmailsRequest(BaseModel):
    profile_ids: list[int]
    outreach_reason: str = ""
    your_name: str = "Akash"
    your_title: str = ""
    who_you_are: str = ""
    what_you_offer: str = ""
    call_to_action: str = ""


class GenerateEmailsRequest(BaseModel):
    profile_ids: list[int]
    outreach_id: int  # Reference to outreach campaign
    outreach_reason: str = ""
    your_name: str = "Akash"
    your_title: str = ""
    who_you_are: str = ""
    what_you_offer: str = ""
    call_to_action: str = ""


class SendReviewedEmailsRequest(BaseModel):
    emails: list[dict]  # List of {id, email, subject, body, founder_name}
    outreach_id: int  # Reference to outreach campaign


class CreateOutreachRequest(BaseModel):
    name: str
    description: str = ""
    strategy: str = ""


@app.post("/api/search")
def search_founders(req: SearchRequest):
    import time
    try:
        print(f"[SEARCH] Starting search for: {req.query}")

        # Generate embedding for the query
        start = time.time()
        response = openai_client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=req.query,
        )
        query_embedding = response.data[0].embedding
        print(f"[SEARCH] Embedding generated in {time.time() - start:.2f}s")

        # Step 1: Get matching IDs and similarity scores via optimized RPC
        start = time.time()
        print(f"[SEARCH] Calling RPC to get matches...")
        result = supabase.rpc(
            "match_founders_fast",
            {
                "query_embedding": query_embedding,
                "match_count": req.limit,
            },
        ).execute()
        print(f"[SEARCH] Match RPC completed in {time.time() - start:.2f}s")

        matches = result.data or []
        if not matches:
            return {"results": [], "count": 0}

        # Step 2: Fetch full profiles for matched IDs
        start = time.time()
        match_ids = [m["id"] for m in matches]
        print(f"[SEARCH] Fetching full profiles for {len(match_ids)} matches...")

        profiles_result = supabase.table("yc_founders").select(
            "id, first_name, last_name, current_company, current_title, batch, company_slug, "
            "company_url, yc_profile_url, all_companies, industries, region, top_company, "
            "avatar_url, company_website, company_domain, email, email_verified, email_catch_all"
        ).in_("id", match_ids).execute()

        print(f"[SEARCH] Profile fetch completed in {time.time() - start:.2f}s")

        # Step 3: Merge similarity scores back into profiles
        profiles_by_id = {p["id"]: p for p in profiles_result.data}
        results = []
        for match in matches:
            if match["id"] in profiles_by_id:
                profile = profiles_by_id[match["id"]]
                profile["similarity"] = match["similarity"]
                results.append(profile)

        print(f"[SEARCH] Returning {len(results)} results")
        return {"results": results, "count": len(results)}
    except Exception as e:
        import traceback
        error_msg = str(e)
        print(f"[SEARCH ERROR] {error_msg}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Search failed: {error_msg}")


def scrape_website(url: str, max_chars: int = 3000) -> str:
    """Scrape and extract text content from a website."""
    try:
        if not url or not url.startswith('http'):
            url = f"https://{url}"

        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
        }
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        # Remove script, style, and nav elements
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
            tag.decompose()

        text = soup.get_text(separator=" ", strip=True)
        # Clean up extra whitespace
        text = " ".join(text.split())
        return text[:max_chars]
    except Exception as e:
        print(f"Warning: Could not scrape {url}: {e}")
        return ""


def check_contacted_founders(profile_ids: list[int], outreach_id: int) -> dict:
    """Check which founders have been contacted for a given outreach campaign.

    Returns a dict mapping founder_id -> contact_date or empty dict if none found.
    """
    if not outreach_id or not profile_ids:
        return {}

    try:
        result = supabase.table("email_history").select(
            "founder_id, sent_at"
        ).eq("outreach_id", outreach_id).in_("founder_id", profile_ids).execute()

        contacted = {}
        if result.data:
            for record in result.data:
                contacted[record["founder_id"]] = record["sent_at"]
        return contacted
    except Exception as e:
        print(f"Warning: Could not check contact history: {e}")
        return {}


def log_email_sent(founder_id: int, email: str, subject: str, outreach_id: int) -> bool:
    """Log a sent email to the email_history table."""
    try:
        supabase.table("email_history").insert({
            "founder_id": founder_id,
            "email": email,
            "subject": subject,
            "outreach_id": outreach_id,
            "sent_at": "now()"
        }).execute()
        return True
    except Exception as e:
        print(f"Warning: Could not log email: {e}")
        return False


def generate_personalized_email(founder: dict, req: GenerateEmailsRequest, website_content: str = ""):
    """Generate a personalized email using OpenAI based on founder profile and outreach reason."""
    try:
        # Build outreach context
        context_parts = []
        if req.who_you_are:
            context_parts.append(f"Who we are: {req.who_you_are}")
        if req.what_you_offer:
            context_parts.append(f"What we offer: {req.what_you_offer}")
        if req.outreach_reason:
            context_parts.append(f"Why we are reaching out: {req.outreach_reason}")
        if req.call_to_action:
            context_parts.append(f"Call to action: {req.call_to_action}")

        outreach_context = "\n".join(context_parts) if context_parts else "We would like to connect with you."

        sign_off = req.your_name
        if req.your_title:
            sign_off += f" - {req.your_title}"

        first_name = founder.get("first_name", "there")
        last_name = founder.get("last_name", "")
        company = founder.get("current_company", "")
        batch = founder.get("batch", "")

        company_info = ""
        if website_content:
            company_info = f"\n\nCOMPANY WEBSITE CONTENT (from {company}):\n{website_content}"

        prompt = f"""You are an expert cold email copywriter. Write a highly personalized outreach email
based on the following information.

OUTREACH CONTEXT:
{outreach_context}

RECIPIENT DETAILS:
- Name: {first_name} {last_name}
- Company: {company}
- YC Batch: {batch}{company_info}

INSTRUCTIONS:
- Write a short, compelling subject line (no more than 8 words)
- Write the email body in plain text format (NOT HTML)
- Reference something SPECIFIC about their company or product from the website content
- Reference their YC background if relevant to the outreach
- Keep it concise (under 150 words)
- Be professional but conversational, not salesy
- End with a clear call to action
- Sign off as {sign_off}
- Do NOT include the subject in the body
- Make it feel personalized, not like a template

Respond in this exact JSON format:
{{"subject": "Your subject line here", "body": "your email body in plain text here"}}
"""

        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
        )

        result = response.choices[0].message.content.strip()
        if result.startswith("```"):
            result = result.split("\n", 1)[1].rsplit("```", 1)[0]

        email_content = json.loads(result)

        # Replace em-dash (—) with regular hyphen (-)
        if email_content.get("subject"):
            email_content["subject"] = email_content["subject"].replace("—", "-")
        if email_content.get("body"):
            email_content["body"] = email_content["body"].replace("—", "-")

        return email_content
    except Exception as e:
        print(f"Error generating email for {founder.get('first_name')}: {str(e)}")
        return None


@app.post("/api/generate-emails")
def generate_emails(req: GenerateEmailsRequest):
    """Generate personalized emails without sending them - for review."""
    if not req.profile_ids:
        raise HTTPException(status_code=400, detail="No profiles selected")

    # Check contact history for this outreach campaign
    contacted = check_contacted_founders(req.profile_ids, req.outreach_id)

    # Fetch founder details
    founders_data = supabase.table("yc_founders").select(
        "id, first_name, last_name, current_company, batch, email, company_website"
    ).in_("id", req.profile_ids).execute()

    founders = founders_data.data
    if not founders:
        raise HTTPException(status_code=404, detail="No founders found")

    generated_emails = []
    already_contacted = []

    for founder in founders:
        founder_id = founder.get("id")
        email = founder.get("email")
        founder_name = f"{founder.get('first_name')} {founder.get('last_name')}"

        # Check if already contacted
        if founder_id in contacted:
            already_contacted.append({
                "founder_id": founder_id,
                "founder_name": founder_name,
                "email": email,
                "company": founder.get("current_company", ""),
                "contacted_at": contacted[founder_id],
            })
            continue

        if not email:
            continue

        try:
            # Scrape website if available
            website_url = founder.get("company_website")
            website_content = ""
            if website_url:
                print(f"[EMAIL GEN] Scraping {website_url}...")
                website_content = scrape_website(website_url)

            # Generate personalized email
            print(f"[EMAIL GEN] Generating email for {founder_name}...")
            email_content = generate_personalized_email(founder, req, website_content)

            if not email_content:
                continue

            generated_emails.append({
                "founder_id": founder_id,
                "founder_name": founder_name,
                "email": email,
                "company": founder.get("current_company", ""),
                "batch": founder.get("batch", ""),
                "subject": email_content.get("subject", ""),
                "body": email_content.get("body", ""),
            })
        except Exception as e:
            print(f"Error generating email for {founder_name}: {str(e)}")
            continue

    return {
        "generated_emails": generated_emails,
        "already_contacted": already_contacted,
        "total": len(generated_emails),
        "skipped": len(already_contacted),
    }


@app.post("/api/send-emails")
def send_emails(req: SendReviewedEmailsRequest):
    """Send pre-generated and reviewed emails."""
    if not SMTP_USERNAME or not SMTP_PASSWORD or not FROM_EMAIL:
        raise HTTPException(status_code=400, detail="Email configuration not set in environment")

    if not req.emails or len(req.emails) == 0:
        raise HTTPException(status_code=400, detail="No emails to send")

    sent_count = 0
    failed_count = 0
    errors = []

    # Validate FROM_EMAIL
    if not is_valid_email(FROM_EMAIL):
        raise HTTPException(status_code=400, detail=f"Invalid FROM_EMAIL: {FROM_EMAIL}")

    try:
        print(f"[SMTP] Connecting to {SMTP_SERVER}:{SMTP_PORT}")
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        print(f"[SMTP] TLS started, attempting login as {SMTP_USERNAME}")
        server.login(SMTP_USERNAME, SMTP_PASSWORD)
        print(f"[SMTP] Login successful")

        for email_data in req.emails:
            recipient_email = email_data.get("email")
            subject = email_data.get("subject", "Hello")
            body = email_data.get("body", "")
            founder_name = email_data.get("founder_name", "")
            founder_id = email_data.get("founder_id")

            if not recipient_email or not subject or not body:
                failed_count += 1
                errors.append(f"{founder_name}: Missing email, subject, or body")
                continue

            # Validate recipient email
            if not is_valid_email(recipient_email):
                failed_count += 1
                errors.append(f"{recipient_email}: Invalid email format")
                continue

            try:
                msg = MIMEMultipart("alternative")
                msg["Subject"] = subject
                msg["From"] = FROM_EMAIL
                msg["To"] = recipient_email

                part = MIMEText(body, "plain")
                msg.attach(part)

                server.sendmail(FROM_EMAIL, recipient_email, msg.as_string())
                sent_count += 1
                print(f"[SEND] Email sent to {founder_name} ({recipient_email})")

                # Log to email history for tracking
                if founder_id:
                    log_email_sent(founder_id, recipient_email, subject, req.outreach_id)

            except Exception as e:
                failed_count += 1
                error_msg = str(e)
                errors.append(f"{recipient_email}: {error_msg}")
                print(f"[SEND ERROR] Failed to send to {founder_name}: {error_msg}")

        server.quit()
        print(f"[SMTP] Connection closed")
    except smtplib.SMTPAuthenticationError as e:
        error_detail = (
            "SMTP Authentication failed. For Gmail:\n"
            "1. Enable 2-Factor Authentication on your Google Account\n"
            "2. Create an App Password (not your regular password): "
            "https://myaccount.google.com/apppasswords\n"
            "3. Use the generated 16-character password in SMTP_PASSWORD\n"
            f"Error: {str(e)}"
        )
        print(f"[SMTP ERROR] {error_detail}")
        raise HTTPException(status_code=401, detail=error_detail)
    except smtplib.SMTPException as e:
        error_detail = f"SMTP Error: {str(e)}\nCheck that SMTP_SERVER and SMTP_PORT are correct."
        print(f"[SMTP ERROR] {error_detail}")
        raise HTTPException(status_code=500, detail=error_detail)
    except Exception as e:
        error_detail = f"Unexpected error: {str(e)}"
        print(f"[ERROR] {error_detail}")
        raise HTTPException(status_code=500, detail=error_detail)

    return {
        "sent_count": sent_count,
        "failed_count": failed_count,
        "errors": errors if errors else None,
    }


@app.get("/api/outreach-history")
def get_outreach_history(outreach_id: int = None):
    """Get email history for a specific outreach campaign with founder details."""
    try:
        if outreach_id:
            result = supabase.table("email_history").select(
                "founder_id, email, subject, outreach_id, sent_at"
            ).eq("outreach_id", outreach_id).order("sent_at", desc=True).execute()
        else:
            result = supabase.table("email_history").select(
                "founder_id, email, subject, outreach_id, sent_at"
            ).order("sent_at", desc=True).execute()

        emails = result.data or []

        # Fetch founder details for all emails
        if emails:
            founder_ids = [e.get("founder_id") for e in emails if e.get("founder_id")]
            if founder_ids:
                founders_result = supabase.table("yc_founders").select(
                    "id, first_name, last_name, current_company, batch"
                ).in_("id", founder_ids).execute()

                founders_map = {f["id"]: f for f in (founders_result.data or [])}

                # Merge founder data with email history
                for email in emails:
                    founder_id = email.get("founder_id")
                    if founder_id in founders_map:
                        founder = founders_map[founder_id]
                        email["founder_name"] = f"{founder.get('first_name', '')} {founder.get('last_name', '')}".strip()
                        email["company"] = founder.get("current_company", "")
                        email["batch"] = founder.get("batch", "")

        return {
            "total": len(emails),
            "emails": emails,
        }
    except Exception as e:
        print(f"Error fetching outreach history: {e}")
        return {
            "total": 0,
            "emails": [],
            "error": str(e),
        }


@app.get("/api/outreach-campaigns")
def get_outreach_campaigns():
    """Get list of all outreach campaigns with email counts and config."""
    try:
        result = supabase.table("outreach").select(
            "id, name, description, strategy, config, created_at"
        ).execute()

        campaigns = []
        for record in result.data or []:
            # Count emails sent for this campaign
            email_count_result = supabase.table("email_history").select(
                "id"
            ).eq("outreach_id", record["id"]).execute()

            campaign_data = {
                "id": record["id"],
                "name": record["name"],
                "description": record.get("description", ""),
                "strategy": record.get("strategy", ""),
                "config": record.get("config") or {},
                "created_at": record["created_at"],
                "emails_sent": len(email_count_result.data or [])
            }
            campaigns.append(campaign_data)

        return {
            "campaigns": sorted(campaigns, key=lambda x: x["created_at"], reverse=True)
        }
    except Exception as e:
        print(f"Error fetching campaigns: {e}")
        return {"campaigns": [], "error": str(e)}


@app.post("/api/outreach-campaigns")
def create_outreach_campaign(req: CreateOutreachRequest):
    """Create a new outreach campaign."""
    try:
        result = supabase.table("outreach").insert({
            "name": req.name,
            "description": req.description,
            "strategy": req.strategy,
        }).execute()

        if result.data:
            return {
                "id": result.data[0]["id"],
                "name": result.data[0]["name"],
                "description": result.data[0].get("description", ""),
                "strategy": result.data[0].get("strategy", ""),
                "config": result.data[0].get("config") or {},
                "created_at": result.data[0]["created_at"],
                "emails_sent": 0
            }
        else:
            raise Exception("Failed to create campaign")
    except Exception as e:
        print(f"Error creating campaign: {e}")
        raise HTTPException(status_code=400, detail=str(e))


class SaveCampaignConfigRequest(BaseModel):
    outreach_id: int
    config: dict


@app.post("/api/outreach-campaigns/save-config")
def save_campaign_config(req: SaveCampaignConfigRequest):
    """Save/update the outreach configuration for a campaign."""
    try:
        print(f"[CONFIG] Saving config for outreach_id {req.outreach_id}: {req.config}")

        result = supabase.table("outreach").update({
            "config": req.config
        }).eq("id", req.outreach_id).execute()

        print(f"[CONFIG] Update result: {result.data}")

        if result.data and len(result.data) > 0:
            print(f"[CONFIG] Config saved successfully")
            return {
                "success": True,
                "config": result.data[0].get("config", {})
            }
        else:
            print(f"[CONFIG] No data returned from update")
            raise Exception(f"Failed to save config - no data returned. Campaign ID: {req.outreach_id}")
    except Exception as e:
        error_msg = str(e)
        print(f"[CONFIG ERROR] Error saving campaign config: {error_msg}")
        raise HTTPException(status_code=400, detail=error_msg)


# --- SQL for outreach campaigns and email history table ---
# Run these in Supabase SQL Editor:
#
# 1. Create outreach campaigns table
# CREATE TABLE IF NOT EXISTS outreach (
#   id bigserial PRIMARY KEY,
#   name text NOT NULL UNIQUE,
#   description text,
#   strategy text,
#   created_at timestamp with time zone DEFAULT now(),
#   updated_at timestamp with time zone DEFAULT now()
# );
#
# 2. Create email history table with outreach reference
# CREATE TABLE IF NOT EXISTS email_history (
#   id bigserial PRIMARY KEY,
#   founder_id bigint NOT NULL REFERENCES yc_founders(id) ON DELETE CASCADE,
#   outreach_id bigint NOT NULL REFERENCES outreach(id) ON DELETE CASCADE,
#   email text NOT NULL,
#   subject text NOT NULL,
#   sent_at timestamp with time zone DEFAULT now(),
#   created_at timestamp with time zone DEFAULT now()
# );
#
# 3. Create indexes for performance
# CREATE INDEX idx_email_history_founder ON email_history(founder_id);
# CREATE INDEX idx_email_history_outreach ON email_history(outreach_id);
# CREATE INDEX idx_email_history_founder_outreach ON email_history(founder_id, outreach_id);
#
# 4. (OPTIONAL) Migrate existing data if you have it
# INSERT INTO outreach (name, description, strategy)
# SELECT DISTINCT outreach_name, 'Existing campaign', 'Default'
# FROM email_history
# WHERE outreach_name IS NOT NULL
# ON CONFLICT DO NOTHING;
#
# --- SQL for optimized match_founders_fast RPC ---
# Run this in Supabase SQL Editor:
# This lightweight function returns only IDs and similarity scores
#
# CREATE OR REPLACE FUNCTION match_founders_fast(
#   query_embedding vector(1536),
#   match_count int
# )
# RETURNS TABLE (
#   id bigint,
#   similarity float
# )
# LANGUAGE plpgsql
# AS $$
# BEGIN
#   RETURN QUERY
#   SELECT
#     yf.id,
#     1 - (yf.embedding <=> query_embedding) AS similarity
#   FROM yc_founders yf
#   ORDER BY yf.embedding <=> query_embedding
#   LIMIT match_count;
# END;
# $$;
