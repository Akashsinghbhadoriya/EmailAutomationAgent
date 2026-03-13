# YC Founders Email Automation Platform

A sophisticated AI-powered email outreach system that combines semantic search with personalized email generation for targeting YC founders.

## 🎯 Features

### Semantic Search
- **12,000+ YC Founders Database** - Search across Supabase with pgvector embeddings
- **Smart Matching** - Find founders by company profile, industry, batch, and more
- **Fast Results** - Optimized two-step query for sub-second search responses

### AI-Powered Email Generation
- **Personalized Content** - Each email references founder's specific company and YC batch
- **Website Scraping** - Automatically fetches and analyzes company websites
- **LLM-Generated** - Uses OpenAI to create compelling, natural-sounding cold emails
- **Professional Tone** - Conversational but not salesy

### Email Tracking & Duplicate Prevention
- **Campaign-Based Tracking** - Track outreach by campaign/product name
- **Prevent Re-contact** - Never send duplicate emails to same person for same campaign
- **Contact History** - View all sent emails organized by campaign
- **Campaign Stats** - See which campaigns have been most active

### Review & Edit Workflow
- **Preview All Emails** - Review generated emails before sending
- **Inline Editing** - Edit any email's subject or body with full control
- **Bulk Sending** - Send confirmed emails in one action
- **Full Control** - No automatic sends, user has complete review control

## 🏗️ Architecture

### Frontend (React + Vite)
- **Campaign Selector** - Create and select outreach campaigns
- **Search Interface** - Semantic search with real-time results
- **Multi-select Checkboxes** - Select multiple founders for outreach
- **Configuration Modal** - Set outreach context and your details
- **Review Page** - Preview and edit all generated emails before sending
- **Duplicate Prevention** - Shows previously contacted founders for campaign
- **Responsive Design** - Works on desktop and mobile

### Backend (FastAPI)
- **`/api/outreach-campaigns`** - GET/POST campaigns with metadata
- **`/api/search`** - Semantic similarity search with embedding-based matching
- **`/api/generate-emails`** - Generate personalized emails, skip already contacted
- **`/api/send-emails`** - Send pre-generated emails via SMTP
- **`/api/outreach-history`** - View sent emails by campaign

### Database (Supabase)
- **outreach** - Campaign metadata (name, description, strategy)
- **email_history** - Sent emails with campaign reference for tracking
- **yc_founders** - 12,000+ founder profiles with embeddings
- **pgvector** - Vector similarity search using cosine distance
- **Optimized RPC** - Fast vector matching returns only IDs + similarity

## 📋 Workflow

```
1. Select Campaign
   Choose existing campaign or create new one → Set name, description, strategy
   ↓
2. Search
   User enters semantic query → Search across 12,000 founders
   ↓
3. Select
   Review results → Select founders via checkboxes
   ↓
4. Configure
   Click "Send Emails" → Fill outreach context (reason, your info, call-to-action)
   ↓
5. Generate
   Click "Generate" → AI generates personalized emails
   Backend scrapes company websites for context
   Skips founders already contacted for this campaign
   ↓
6. Review
   View all generated emails → Edit any as needed
   See which founders were already contacted
   ↓
7. Send
   Click "Send All" → Bulk send via SMTP
   All emails logged to campaign history for tracking
```

## 🚀 Getting Started

### Prerequisites
- Python 3.13+
- Node.js 18+
- Supabase account with pgvector extension
- OpenAI API key
- Gmail/SMTP credentials

### Backend Setup

1. **Install dependencies**
```bash
pip install -r requirements.txt
```

2. **Create `.env` file**
```bash
OPENAI_API_KEY=sk-...
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_KEY=eyJ...
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-app-password
FROM_EMAIL=your-email@gmail.com
```

3. **Set up Supabase**

Run these SQL commands in Supabase SQL Editor:

**Outreach Campaigns Table:**
```sql
CREATE TABLE IF NOT EXISTS outreach (
  id bigserial PRIMARY KEY,
  name text NOT NULL UNIQUE,
  description text,
  strategy text,
  created_at timestamp with time zone DEFAULT now(),
  updated_at timestamp with time zone DEFAULT now()
);
```

**Email History Table (for tracking):**
```sql
CREATE TABLE IF NOT EXISTS email_history (
  id bigserial PRIMARY KEY,
  founder_id bigint NOT NULL REFERENCES yc_founders(id) ON DELETE CASCADE,
  outreach_id bigint NOT NULL REFERENCES outreach(id) ON DELETE CASCADE,
  email text NOT NULL,
  subject text NOT NULL,
  sent_at timestamp with time zone DEFAULT now(),
  created_at timestamp with time zone DEFAULT now()
);

CREATE INDEX idx_email_history_founder ON email_history(founder_id);
CREATE INDEX idx_email_history_outreach ON email_history(outreach_id);
CREATE INDEX idx_email_history_founder_outreach ON email_history(founder_id, outreach_id);
```

**Optimized Search RPC Function:**
```sql
CREATE OR REPLACE FUNCTION match_founders_fast(
  query_embedding vector(1536),
  match_count int
)
RETURNS TABLE (
  id bigint,
  similarity float
)
LANGUAGE plpgsql
AS $$
BEGIN
  RETURN QUERY
  SELECT
    yf.id,
    1 - (yf.embedding <=> query_embedding) AS similarity
  FROM yc_founders yf
  ORDER BY yf.embedding <=> query_embedding
  LIMIT match_count;
END;
$$;
```

4. **Run backend**
```bash
uvicorn search_api:app --port 8000 --reload
```

### Frontend Setup

1. **Install dependencies**
```bash
cd frontend
npm install
```

2. **Run development server**
```bash
npm run dev
```

The app will be available at `http://localhost:5173`

## 📁 Project Structure

```
EmailAutomation/
├── search_api.py              # FastAPI backend
├── requirements.txt           # Python dependencies
├── .env                       # Environment variables
│
├── frontend/
│   ├── src/
│   │   ├── App.jsx           # Main React app with search & email workflow
│   │   ├── App.css           # Styling (dark theme)
│   │   └── main.jsx
│   ├── package.json
│   └── vite.config.js
│
├── README.md                  # This file
├── CLAUDE.md                  # Implementation details for Claude Code
└── .gitignore
```

## 🔑 Key Technologies

- **Frontend**: React 19, Vite, CSS3
- **Backend**: FastAPI, Supabase, OpenAI
- **Database**: PostgreSQL with pgvector
- **Search**: Cosine similarity on embeddings
- **Email**: SMTP via Gmail
- **Scraping**: BeautifulSoup for website analysis

## 📊 API Endpoints

### List/Create Outreach Campaigns
```
GET /api/outreach-campaigns
Returns: {
  "campaigns": [{
    "id": int,
    "name": string,
    "description": string,
    "strategy": string,
    "created_at": timestamp,
    "emails_sent": int
  }, ...]
}

POST /api/outreach-campaigns
Body: {
  "name": string,
  "description": string,
  "strategy": string
}
Returns: { "id": int, "name": string, ... }
```

### Search Founders
```
POST /api/search
Body: { "query": string, "limit": int }
Returns: { "results": [...], "count": int }
```

### Generate Emails
```
POST /api/generate-emails
Body: {
  "profile_ids": [int],
  "outreach_id": int,
  "outreach_reason": string,
  "your_name": string,
  "your_title": string,
  "who_you_are": string,
  "what_you_offer": string,
  "call_to_action": string
}
Returns: {
  "generated_emails": [...],
  "already_contacted": [...],
  "total": int,
  "skipped": int
}
```

### Send Emails
```
POST /api/send-emails
Body: {
  "emails": [{
    "founder_id": int,
    "founder_name": string,
    "email": string,
    "subject": string,
    "body": string
  }, ...],
  "outreach_id": int
}
Returns: { "sent_count": int, "failed_count": int, "errors": [...] }
```

### Get Campaign History
```
GET /api/outreach-history?outreach_id=1
Returns: {
  "total": int,
  "emails": [{
    "founder_id": int,
    "email": string,
    "subject": string,
    "outreach_id": int,
    "sent_at": timestamp
  }, ...]
}
```

## ⚙️ Configuration

### Email Template Personalization

The system personalizes emails using:
- **Founder name** - Referenced in greeting
- **Company website** - Scraped for context
- **YC batch** - Mentioned if relevant
- **Your context** - Your company details and offer

### OpenAI Model

Currently uses `gpt-4o-mini` for cost-efficiency. Change in `search_api.py`:
```python
response = openai_client.chat.completions.create(
    model="gpt-4o-mini",  # Change to gpt-4-turbo for higher quality
    messages=[...],
    temperature=0.7,
)
```

### Search Limits

Change results limit in frontend:
```javascript
const res = await fetch('/api/search', {
  method: 'POST',
  body: JSON.stringify({ query: query.trim(), limit: 20 })
})
```

## 🔍 Performance

- **Search**: ~2 seconds (embedding generation + vector search)
- **Email Generation**: ~30 seconds for 10 founders (includes website scraping)
- **Bulk Send**: ~5-10 seconds for 10 emails

## 🐛 Troubleshooting

### Search times out
- Ensure `match_founders_fast` RPC exists in Supabase
- Check that query embeddings are being generated correctly
- Verify SUPABASE_URL and SUPABASE_KEY are correct

### Emails not generating
- Check OpenAI API key is valid
- Verify website scraping is working (check logs)
- Ensure all required fields in outreach context are filled

### Emails not sending
- Verify SMTP credentials (Gmail requires app-specific password)
- Check email addresses are valid in database
- Ensure FROM_EMAIL matches SMTP account

## 📝 Notes

- Website scraping has 10-second timeout per site
- Emails are limited to 150 words for professionalism
- Database requires pgvector extension enabled
- All emails sent via SMTP are logged in console

## 🎓 Educational Purpose

This project demonstrates:
- Vector embeddings and semantic search
- AI-powered personalization
- Web scraping and data extraction
- FastAPI development
- React state management
- Modal workflows and form handling

## 📄 License

Private project - all rights reserved
