# Claude Code Implementation Guide

This document provides context for Claude Code to understand the project structure and make effective changes.

## 🎯 Project Overview

YC Founders Email Automation - An AI-powered platform for semantic search and personalized cold email generation to YC founders.

**Tech Stack:**
- Frontend: React 19 + Vite + CSS
- Backend: FastAPI + Python 3.13
- Database: Supabase (PostgreSQL + pgvector)
- AI: OpenAI (embeddings + GPT-4 mini)
- Email: SMTP (Gmail)

## 📨 Outreach Campaign Management & Duplicate Prevention

The system uses a dedicated outreach campaigns table to manage multiple independent campaigns:

**How it works:**
1. User selects or creates an outreach campaign (name, description, strategy)
2. Each campaign gets a unique ID stored in `outreach` table
3. User searches for founders and selects ones to contact
4. During email generation, backend checks `email_history` for this campaign
5. Founders already contacted for this specific campaign are excluded
6. Review page shows previously contacted founders (green badges)
7. After sending, emails are logged with campaign reference

**Database Schema:**
- `outreach` table - Campaign metadata (id, name, description, strategy, created_at)
- `email_history` table - Tracks all sent emails (founder_id, outreach_id, email, subject, sent_at)
- Indexes on: outreach_id, founder_id, and combined (founder_id, outreach_id)

**Benefits:**
- Multiple independent campaigns for different products/initiatives
- Never accidentally re-contact the same person for the same campaign
- Can reach same person for different campaigns
- See detailed contact history per campaign
- Understand outreach effectiveness by campaign
- Easy to track which campaigns are most active

## 🏗️ Architecture

### Frontend (React)
- **Location**: `/frontend/src/`
- **Main Component**: [App.jsx](frontend/src/App.jsx)
- **Styles**: [App.css](frontend/src/App.css)
- **State Management**: React hooks (useState)
- **API Calls**: Fetch API to backend endpoints

**Key State Variables:**
```javascript
// Campaign management
- selectedCampaign: Current campaign object {id, name, description, strategy}
- campaigns: Array of all available campaigns
- showCampaignModal: Boolean for campaign selection modal
- loadingCampaigns: Boolean for loading state
- showCreateCampaign: Boolean for campaign creation form
- newCampaignForm: Object with campaign input data

// Search and selection
- query: Search query string
- results: Array of founder profiles from search
- selected: Set of selected founder IDs
- showEmailModal: Boolean for configuration modal
- showReviewPage: Boolean for review/edit page
- emailForm: Object with outreach configuration
- generatedEmails: Array of AI-generated emails
- alreadyContacted: Array of previously contacted founders
- editingEmailId: Index of email being edited
```

### Backend (FastAPI)
- **Location**: [search_api.py](search_api.py)
- **Port**: 8000 (default)
- **CORS**: Enabled for localhost:5173, 5174

**Key Endpoints:**
1. `GET /api/outreach-campaigns` - List all campaigns
2. `POST /api/outreach-campaigns` - Create new campaign
3. `POST /api/search` - Semantic search across founders
4. `POST /api/generate-emails` - AI email generation (with duplicate check per campaign)
5. `POST /api/send-emails` - SMTP email sending (logs to history with campaign ref)
6. `GET /api/outreach-history?outreach_id=...` - View campaign history

**Key Functions:**
- `check_contacted_founders()` - Checks if founders were contacted for a campaign
- `log_email_sent()` - Records sent email with campaign reference
- `scrape_website()` - Fetches company website content
- `generate_personalized_email()` - Creates AI email
- `search_founders()` - Vector similarity search
- `generate_emails()` - Batch email generation with duplicate prevention
- `send_emails()` - Bulk SMTP sending with history logging

### Database (Supabase)

**Tables:**

1. **yc_founders** - Core founder data
   - Columns: `id`, `first_name`, `last_name`, `current_company`, `current_title`, `batch`
   - Contact: `email`, `email_verified`
   - Web: `company_website`, `company_domain`
   - AI: `embedding` (vector(1536) - OpenAI embeddings)
   - Other: `avatar_url`, `yc_profile_url`

2. **outreach** - Campaign metadata
   - Columns: `id`, `name` (UNIQUE), `description`, `strategy`
   - Timestamps: `created_at`, `updated_at`
   - One campaign = One product/initiative

3. **email_history** - Sent email tracking
   - Columns: `id`, `founder_id` (FK yc_founders), `outreach_id` (FK outreach)
   - Content: `email`, `subject`
   - Timestamps: `sent_at`, `created_at`
   - Indexes: On founder_id, outreach_id, and combined (founder_id, outreach_id)

**Critical RPC Function:**
- `match_founders_fast(query_embedding, match_count)` - Returns id + similarity (lightweight)

## 📋 Feature Workflow

### 0. Campaign Selection
```
User opens app (showCampaignModal = true)
  ↓
Frontend: Show campaign selection modal
  ↓
User can:
  - Click existing campaign (handleSelectCampaign)
  - Click "Create New Campaign" (setShowCreateCampaign = true)
  ↓
Backend: POST /api/outreach-campaigns with name/description/strategy
  ↓
selectedCampaign set, showCampaignModal = false
  ↓
User sees campaign name in header, proceeds to search
```

### 1. Search Flow
```
User enters semantic query
  ↓
Frontend: POST /api/search with query + limit
  ↓
Backend:
  - Generate embedding via OpenAI (text-embedding-3-small)
  - Call match_founders_fast RPC (lightweight)
  - Fetch full profiles for matched IDs
  - Merge similarity scores
  ↓
Frontend: Display results with checkboxes
```

### 2. Email Generation Flow
```
User selects founders + fills outreach form
  ↓
Frontend: POST /api/generate-emails with outreach_id
  ↓
Backend:
  - Call check_contacted_founders() for this campaign
  - For each NEW founder (not already contacted):
    * Scrape company_website if available
    * Call generate_personalized_email()
    * Build OpenAI prompt with context
    * Return subject + body
  - Return generated_emails + already_contacted arrays
  ↓
Frontend: Show review page with:
  - New emails to send
  - Already contacted section (green badges)
```

### 3. Email Review & Edit
```
User views generated emails
  ↓
User can click "Edit" on any email
  ↓
Edit mode shows subject and body textarea
  ↓
User makes changes and clicks "Done Editing"
  ↓
Preview shows updated email
```

### 4. Email Sending Flow
```
User clicks "Send All X Emails"
  ↓
Frontend: POST /api/send-emails with emails + outreach_id
  ↓
Backend:
  - Connect to SMTP server
  - For each email:
    - Create MIME message
    - Send via SMTP
    - Call log_email_sent() to track in email_history table
    - Track successes/failures
  ↓
Return results to frontend with sent_count/failed_count
  ↓
Frontend: Clear selection and show success message
```

## 🔧 Common Tasks

### Adding New Search Filters
1. Update `GenerateEmailsRequest` model in [search_api.py](search_api.py)
2. Modify the RPC query in `search_founders()`
3. Update frontend form to collect new filter

### Changing Email Personalization
1. Edit the OpenAI prompt in `generate_personalized_email()` function
2. Modify the context_parts construction to include new data
3. Test by generating emails for a few founders

### Updating Email Template
The template is in the OpenAI prompt. Key variables:
- `{first_name}`, `{last_name}` - Founder name
- `{company}` - Current company
- `{batch}` - YC batch
- `{website_content}` - Scraped website (optional)
- `{req.your_name}`, `{req.your_title}` - Your details
- `{req.outreach_reason}` - Why you're reaching out

### Adding Email History
Would require:
1. New Supabase table: `sent_emails`
2. Backend endpoint to log sent emails
3. Frontend component to display history
4. API call after successful send

### Improving Email Quality
Options:
1. Use `gpt-4-turbo` instead of `gpt-4o-mini`
2. Increase context in website scraping
3. Add more founder context to prompt
4. Include industry-specific language

## 🔑 Environment Variables

Required in `.env`:
```
OPENAI_API_KEY=sk-...
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_KEY=eyJ...
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=app-password-not-account-password
FROM_EMAIL=your-email@gmail.com
```

## 📦 Dependencies

### Backend
```
fastapi==0.104.1
uvicorn==0.24.0
python-dotenv==1.0.0
openai==1.3.0
supabase==2.0.0
requests==2.31.0
beautifulsoup4==4.12.0
```

### Frontend
```
react==19.2.0
react-dom==19.2.0
vite==7.3.1
```

## 🚀 Development Workflow

### Starting Development
```bash
# Terminal 1 - Backend
cd /Users/akashsingh/EmailAutomation
source venv/bin/activate
uvicorn search_api:app --reload --port 8000

# Terminal 2 - Frontend
cd frontend
npm run dev
```

### Testing Endpoints
```bash
# Search
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{"query": "B2B SaaS", "limit": 20}'

# Generate emails
curl -X POST http://localhost:8000/api/generate-emails \
  -H "Content-Type: application/json" \
  -d '{
    "profile_ids": [1, 2],
    "outreach_reason": "hiring",
    "your_name": "Akash"
  }'
```

### Debugging
- Backend logs print to console in real-time
- Use browser DevTools for frontend debugging
- Check Supabase dashboard for database issues
- Monitor API calls in Network tab

## 🎨 UI/UX Components

### Modal (Configuration)
- **File**: [App.jsx](frontend/src/App.jsx) lines 315-409
- **Styles**: [App.css](frontend/src/App.css) `.modal-*` classes
- **State**: `showEmailModal`, `emailForm`

### Review Page
- **File**: [App.jsx](frontend/src/App.jsx) lines 229-313
- **Styles**: [App.css](frontend/src/App.css) `.review-*` classes
- **State**: `showReviewPage`, `generatedEmails`, `editingEmailId`

### Search Results
- **File**: [App.jsx](frontend/src/App.jsx) lines 115-227
- **Features**: Checkboxes, select all, email display
- **State**: `selected`, `results`

## ⚡ Performance Notes

**Bottlenecks:**
- OpenAI API calls (1-2s per request)
- Website scraping (5-10s per site)
- Vector search on large dataset

**Optimizations Done:**
- Two-step search (vector match → full fetch)
- Parallel website scraping (possible future)
- Cached embeddings in database
- Batch email generation

**Potential Improvements:**
- Implement email queue system
- Add caching for website scraping
- Use async/await for concurrent operations
- Implement rate limiting

## 🔒 Security Considerations

**Current Implementation:**
- CORS restricted to localhost (development only)
- SMTP password via environment variable
- No user authentication (intended for single user)

**For Production:**
- Add user authentication
- Implement API rate limiting
- Add request validation
- Use encrypted environment variables
- Add email verification
- Implement audit logging

## 📊 Deployment Notes

**Frontend:**
- Build with `npm run build`
- Deploy to Vercel, Netlify, or any static host
- Update `CORS_ORIGINS` in search_api.py with production domain

**Backend:**
- Deploy to Railway, Heroku, AWS Lambda, or similar
- Ensure environment variables are set on platform
- Database must be Supabase (or PostgreSQL with pgvector)

**Database:**
- Supabase free tier includes pgvector
- Required table schema must exist
- RPC function must be created manually

## 🐛 Known Issues & Fixes

**Issue**: Search times out
- **Cause**: Vector search on 12,000 records without proper indexing
- **Fix**: Use optimized `match_founders_fast` RPC function

**Issue**: Emails not generating
- **Cause**: OpenAI API rate limit or invalid key
- **Fix**: Check API key, implement retry logic

**Issue**: Website scraping fails silently
- **Cause**: 10-second timeout too short
- **Fix**: Increase timeout or implement async scraping

## 📚 References

- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [React Hooks Documentation](https://react.dev/reference/react/hooks)
- [Supabase Python Client](https://supabase.com/docs/reference/python)
- [OpenAI API Documentation](https://platform.openai.com/docs)
- [pgvector Documentation](https://github.com/pgvector/pgvector)

## ✅ Code Quality Standards

**Followed:**
- Clear function naming
- Docstrings for complex functions
- Error handling with try/except
- Logging with print statements
- Type hints in Pydantic models
- CSS organization with sections

**Future Improvements:**
- Add unit tests
- Use async/await
- Add TypeScript to frontend
- Implement error boundaries
- Add comprehensive logging

## 🎓 Learning Resources

This project demonstrates:
- Vector embeddings and semantic search
- LLM prompting and personalization
- Web scraping techniques
- SMTP email sending
- API design with FastAPI
- React state management
- Modal and form workflows
- Database design for AI applications

---

**Last Updated**: March 2026
**Maintained By**: Akash Singh
**Version**: 1.0 - Complete Email Generation & Review Workflow
