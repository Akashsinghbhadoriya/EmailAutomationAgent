import { useState, useEffect } from 'react'
import './App.css'

function App() {
  // Campaign management
  const [selectedCampaign, setSelectedCampaign] = useState(null)
  const [campaigns, setCampaigns] = useState([])
  const [showCampaignModal, setShowCampaignModal] = useState(true)
  const [loadingCampaigns, setLoadingCampaigns] = useState(true)
  const [showCreateCampaign, setShowCreateCampaign] = useState(false)
  const [newCampaignForm, setNewCampaignForm] = useState({
    name: '',
    description: '',
    strategy: ''
  })
  const [campaignHistory, setCampaignHistory] = useState([])
  const [loadingHistory, setLoadingHistory] = useState(false)
  const [showCampaignHistory, setShowCampaignHistory] = useState(false)

  // Search and selection
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [loading, setLoading] = useState(false)
  const [searched, setSearched] = useState(false)
  const [selected, setSelected] = useState(new Set())
  const [sending, setSending] = useState(false)
  const [showEmailModal, setShowEmailModal] = useState(false)
  const [showReviewPage, setShowReviewPage] = useState(false)
  const [emailForm, setEmailForm] = useState({
    campaign_name: '',
    outreach_reason: '',
    your_name: 'Akash',
    your_title: '',
    who_you_are: '',
    what_you_offer: '',
    call_to_action: ''
  })
  const [generatedEmails, setGeneratedEmails] = useState([])
  const [alreadyContacted, setAlreadyContacted] = useState([])
  const [generating, setGenerating] = useState(false)
  const [editingEmailId, setEditingEmailId] = useState(null)

  // Fetch campaigns on component mount
  useEffect(() => {
    fetchCampaigns()
  }, [])

  const fetchCampaigns = async () => {
    setLoadingCampaigns(true)
    try {
      const res = await fetch('/api/outreach-campaigns')
      const data = await res.json()
      setCampaigns(data.campaigns || [])
    } catch (err) {
      console.error('Failed to fetch campaigns:', err)
      setCampaigns([])
    } finally {
      setLoadingCampaigns(false)
    }
  }

  const handleCreateCampaign = async (e) => {
    e.preventDefault()
    if (!newCampaignForm.name.trim()) {
      alert('Please enter a campaign name')
      return
    }

    try {
      const res = await fetch('/api/outreach-campaigns', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newCampaignForm),
      })
      const newCampaign = await res.json()
      setSelectedCampaign(newCampaign)
      setShowCampaignModal(false)
      setShowCreateCampaign(false)
      setNewCampaignForm({ name: '', description: '', strategy: '' })
      setCampaigns([newCampaign, ...campaigns])
    } catch (err) {
      console.error('Failed to create campaign:', err)
      alert('Failed to create campaign: ' + err.message)
    }
  }

  const fetchCampaignHistory = async (outreach_id) => {
    setLoadingHistory(true)
    try {
      const res = await fetch(`/api/outreach-history?outreach_id=${outreach_id}`)
      const data = await res.json()
      setCampaignHistory(data.emails || [])
    } catch (err) {
      console.error('Failed to fetch campaign history:', err)
      setCampaignHistory([])
    } finally {
      setLoadingHistory(false)
    }
  }

  const handleSelectCampaign = (campaign) => {
    setSelectedCampaign(campaign)
    setShowCampaignModal(false)
    fetchCampaignHistory(campaign.id)

    // Load saved configuration for this campaign
    if (campaign.config && Object.keys(campaign.config).length > 0) {
      setEmailForm(prev => ({
        ...prev,
        campaign_name: campaign.config.campaign_name || '',
        outreach_reason: campaign.config.outreach_reason || '',
        your_name: campaign.config.your_name || 'Akash',
        your_title: campaign.config.your_title || '',
        who_you_are: campaign.config.who_you_are || '',
        what_you_offer: campaign.config.what_you_offer || '',
        call_to_action: campaign.config.call_to_action || ''
      }))
    }
  }

  const handleSearch = async (e) => {
    e.preventDefault()
    if (!query.trim()) return
    if (!selectedCampaign) {
      alert('Please select a campaign first')
      return
    }

    setLoading(true)
    setSearched(true)
    setSelected(new Set())
    try {
      const res = await fetch('/api/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: query.trim(), limit: 20 }),
      })
      const data = await res.json()
      let searchResults = data.results || []

      // Filter out founders already contacted for this campaign
      if (selectedCampaign && selectedCampaign.id) {
        try {
          const historyRes = await fetch(`/api/outreach-history?outreach_id=${selectedCampaign.id}`)
          const historyData = await historyRes.json()
          const contactedIds = new Set(historyData.emails.map(e => e.founder_id))
          searchResults = searchResults.filter(result => !contactedIds.has(result.id))
        } catch (err) {
          console.error('Could not filter contacted founders:', err)
          // If filtering fails, still show all results
        }
      }

      setResults(searchResults)
    } catch (err) {
      console.error('Search failed:', err)
      setResults([])
    } finally {
      setLoading(false)
    }
  }

  const handleToggleSelect = (id) => {
    const newSelected = new Set(selected)
    if (newSelected.has(id)) {
      newSelected.delete(id)
    } else {
      newSelected.add(id)
    }
    setSelected(newSelected)
  }

  const handleSelectAll = (e) => {
    if (e.target.checked) {
      setSelected(new Set(results.map(f => f.id)))
    } else {
      setSelected(new Set())
    }
  }

  const selectedProfiles = results.filter(f => selected.has(f.id))

  const handleOpenEmailModal = () => {
    setShowEmailModal(true)
  }

  const handleCloseEmailModal = () => {
    setShowEmailModal(false)
  }

  const handleEmailFormChange = (e) => {
    const { name, value } = e.target
    setEmailForm(prev => ({ ...prev, [name]: value }))
  }

  const handleGenerateEmails = async (e) => {
    e.preventDefault()
    if (selectedProfiles.length === 0) return
    if (!emailForm.outreach_reason.trim()) {
      alert('Please fill in why you are reaching out')
      return
    }

    const profileIds = selectedProfiles.map(p => p.id)
    setGenerating(true)
    try {
      // Save the configuration to the campaign
      console.log('Saving config for campaign:', selectedCampaign.id)
      const configRes = await fetch('/api/outreach-campaigns/save-config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          outreach_id: selectedCampaign.id,
          config: {
            campaign_name: emailForm.campaign_name,
            outreach_reason: emailForm.outreach_reason,
            your_name: emailForm.your_name,
            your_title: emailForm.your_title,
            who_you_are: emailForm.who_you_are,
            what_you_offer: emailForm.what_you_offer,
            call_to_action: emailForm.call_to_action
          }
        }),
      })
      const configData = await configRes.json()
      if (!configRes.ok) {
        console.error('Config save failed:', configData)
      } else {
        console.log('Config saved successfully:', configData)
      }

      // Generate the emails
      const res = await fetch('/api/generate-emails', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          profile_ids: profileIds,
          outreach_id: selectedCampaign.id,
          ...emailForm
        }),
      })
      const data = await res.json()
      if (data.generated_emails && data.generated_emails.length > 0) {
        setGeneratedEmails(data.generated_emails)
        setAlreadyContacted(data.already_contacted || [])
        setShowReviewPage(true)
        setShowEmailModal(false)
      } else if (data.already_contacted && data.already_contacted.length > 0) {
        alert(`All ${data.already_contacted.length} selected founders have already been contacted for this campaign!`)
      } else {
        alert('No emails could be generated. Please check the data.')
      }
    } catch (err) {
      console.error('Generation failed:', err)
      alert('Failed to generate emails: ' + err.message)
    } finally {
      setGenerating(false)
    }
  }

  const handleUpdateEmail = (index, field, value) => {
    const updated = [...generatedEmails]
    updated[index] = { ...updated[index], [field]: value }
    setGeneratedEmails(updated)
  }

  const handleSendEmails = async () => {
    if (!generatedEmails || generatedEmails.length === 0) return

    setSending(true)
    try {
      // Send the emails
      const res = await fetch('/api/send-emails', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          emails: generatedEmails,
          outreach_id: selectedCampaign.id
        }),
      })
      const data = await res.json()
      alert(`Emails sent successfully! ${data.sent_count} sent, ${data.failed_count} failed.`)
      setSelected(new Set())
      setShowReviewPage(false)
      setGeneratedEmails([])
      setAlreadyContacted([])
    } catch (err) {
      console.error('Send failed:', err)
      alert('Failed to send emails: ' + err.message)
    } finally {
      setSending(false)
    }
  }

  if (showCampaignModal && !selectedCampaign) {
    return (
      <div className="app">
        <div className="campaign-modal-overlay">
          <div className="campaign-modal">
            <h2>Select or Create Outreach Campaign</h2>
            {loadingCampaigns ? (
              <div className="loading-state">
                <span className="spinner" />
                <p>Loading campaigns...</p>
              </div>
            ) : showCreateCampaign ? (
              <form onSubmit={handleCreateCampaign} className="campaign-form">
                <div className="form-group">
                  <label>Campaign Name *</label>
                  <input
                    type="text"
                    value={newCampaignForm.name}
                    onChange={(e) => setNewCampaignForm({ ...newCampaignForm, name: e.target.value })}
                    placeholder="e.g. Product X Hiring, API Partnership"
                    required
                  />
                </div>
                <div className="form-group">
                  <label>Description</label>
                  <textarea
                    value={newCampaignForm.description}
                    onChange={(e) => setNewCampaignForm({ ...newCampaignForm, description: e.target.value })}
                    placeholder="What is this campaign for?"
                    rows="3"
                  />
                </div>
                <div className="form-group">
                  <label>Strategy</label>
                  <input
                    type="text"
                    value={newCampaignForm.strategy}
                    onChange={(e) => setNewCampaignForm({ ...newCampaignForm, strategy: e.target.value })}
                    placeholder="e.g. Cold outreach, Warm introduction"
                  />
                </div>
                <div className="form-actions">
                  <button type="button" onClick={() => setShowCreateCampaign(false)} className="btn-secondary">
                    Back
                  </button>
                  <button type="submit" className="btn-primary">
                    Create Campaign
                  </button>
                </div>
              </form>
            ) : (
              <>
                <div className="campaigns-list">
                  {campaigns.length === 0 ? (
                    <p className="empty-state">No campaigns yet. Create one to get started!</p>
                  ) : (
                    campaigns.map(campaign => (
                      <div
                        key={campaign.id}
                        className="campaign-card"
                        onClick={() => handleSelectCampaign(campaign)}
                      >
                        <div className="campaign-header">
                          <h3>{campaign.name}</h3>
                          <span className="campaign-count">{campaign.emails_sent} emails sent</span>
                        </div>
                        {campaign.description && <p className="campaign-desc">{campaign.description}</p>}
                        {campaign.strategy && <p className="campaign-strategy">Strategy: {campaign.strategy}</p>}
                        <p className="campaign-date">{new Date(campaign.created_at).toLocaleDateString()}</p>
                      </div>
                    ))
                  )}
                </div>
                <button
                  onClick={() => setShowCreateCampaign(true)}
                  className="btn-primary"
                  style={{ width: '100%', marginTop: '1rem' }}
                >
                  Create New Campaign
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="app">
      <div className="hero">
        <div className="campaign-selector">
          <button
            onClick={() => setShowCampaignModal(true)}
            className="campaign-button"
          >
            📋 {selectedCampaign ? selectedCampaign.name : 'Select Campaign'}
          </button>
          {selectedCampaign && (
            <button
              onClick={() => setShowCampaignHistory(!showCampaignHistory)}
              className="campaign-button history-btn"
              title="View sent emails for this campaign"
            >
              📧 History ({campaignHistory.length})
            </button>
          )}
        </div>
        <h1>YC Founders Search</h1>
        <p className="subtitle">Semantic search across 12,000+ YC founders</p>

        <form onSubmit={handleSearch} className="search-form">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. AI healthcare founders in recent batches..."
            className="search-input"
          />
          <button type="submit" disabled={loading} className="search-btn">
            {loading ? (
              <span className="spinner" />
            ) : (
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <circle cx="11" cy="11" r="8" />
                <line x1="21" y1="21" x2="16.65" y2="16.65" />
              </svg>
            )}
          </button>
        </form>
      </div>

      {showCampaignHistory && selectedCampaign && (
        <div className="campaign-history-panel">
          <div className="history-header">
            <h2>Campaign History: {selectedCampaign.name}</h2>
            <button
              onClick={() => setShowCampaignHistory(false)}
              className="close-btn"
            >
              ✕
            </button>
          </div>

          {loadingHistory ? (
            <div className="loading-state">
              <span className="spinner" />
              <p>Loading campaign history...</p>
            </div>
          ) : campaignHistory.length === 0 ? (
            <p className="empty-state">No emails sent yet for this campaign</p>
          ) : (
            <div className="history-list">
              <p className="history-count">Total emails sent: {campaignHistory.length}</p>
              {campaignHistory.map((email, idx) => (
                <div key={idx} className="history-item">
                  <div className="history-item-header">
                    <div className="history-item-title">
                      <h4>{email.subject}</h4>
                      {email.founder_name && (
                        <p className="history-founder-name">👤 {email.founder_name}</p>
                      )}
                    </div>
                    <span className="history-date">
                      {new Date(email.sent_at).toLocaleDateString()} {new Date(email.sent_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                    </span>
                  </div>
                  <div className="history-item-details">
                    <p className="history-email">📧 {email.email}</p>
                    {email.company && (
                      <p className="history-company">🏢 {email.company}</p>
                    )}
                    {email.batch && (
                      <p className="history-batch">📅 Batch: {email.batch}</p>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {loading && (
        <div className="loading-state">
          <span className="spinner large" />
          <p>Searching across YC founders...</p>
        </div>
      )}

      {!loading && searched && results.length === 0 && (
        <div className="empty-state">
          <p>No new founders found.</p>
          <p style={{ fontSize: '13px', marginTop: '8px', color: '#94a3b8' }}>
            Note: Founders already contacted for "{selectedCampaign?.name}" are filtered out.
          </p>
        </div>
      )}

      {!loading && results.length > 0 && (
        <div className="results-container">
          <div className="results-header">
            <div className="results-count-section">
              <input
                type="checkbox"
                checked={selected.size === results.length && results.length > 0}
                onChange={handleSelectAll}
                className="select-all-checkbox"
              />
              <p className="results-count">{results.length} results</p>
            </div>
            {selected.size > 0 && (
              <div className="selection-actions">
                <span className="selected-count">{selected.size} selected</span>
                <button
                  className="send-btn"
                  onClick={handleOpenEmailModal}
                  disabled={sending || selectedProfiles.filter(p => p.email).length === 0}
                >
                  {sending ? 'Sending...' : `Send Emails (${selectedProfiles.filter(p => p.email).length})`}
                </button>
              </div>
            )}
          </div>

          {selected.size > 0 && (
            <div className="selected-emails-panel">
              <h3>Selected Emails ({selectedProfiles.filter(p => p.email).length})</h3>
              <div className="selected-emails-list">
                {selectedProfiles.map((f) => (
                  <div key={f.id} className="selected-email-item">
                    <span className="selected-name">{f.first_name} {f.last_name}</span>
                    {f.email ? (
                      <span className="selected-email">{f.email}</span>
                    ) : (
                      <span className="no-email">No email available</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="results">
            {results.map((f) => (
              <div key={f.id} className={`card ${selected.has(f.id) ? 'selected' : ''}`}>
                <div className="card-top">
                  <input
                    type="checkbox"
                    checked={selected.has(f.id)}
                    onChange={() => handleToggleSelect(f.id)}
                    className="card-checkbox"
                  />
                  <div className="card-identity">
                    {f.avatar_url ? (
                      <img src={f.avatar_url} alt="" className="avatar" />
                    ) : (
                      <div className="avatar placeholder">
                        {(f.first_name?.[0] || '') + (f.last_name?.[0] || '')}
                      </div>
                    )}
                    <div>
                      <h2 className="name">{f.first_name} {f.last_name}</h2>
                      <p className="role">
                        {f.current_title && f.current_company
                          ? `${f.current_title} at ${f.current_company}`
                          : f.current_company || f.current_title || ''}
                      </p>
                      {f.email && (
                        <a href={`mailto:${f.email}`} className="card-email-link">
                          {f.email}
                        </a>
                      )}
                    </div>
                  </div>
                  <span className="similarity">{(f.similarity * 100).toFixed(1)}%</span>
                </div>

                <div className="tags">
                  {f.batch && <span className="tag batch">{f.batch}</span>}
                  {f.top_company && <span className="tag top">Top Company</span>}
                  {f.region && f.region !== 'Unspecified' && (
                    <span className="tag region">{f.region}</span>
                  )}
                  {f.industries && f.industries.split(',').slice(0, 3).map((ind, i) => (
                    <span key={i} className="tag industry">{ind.trim()}</span>
                  ))}
                </div>

                {f.all_companies && (
                  <p className="all-companies">
                    <span>Companies:</span> {f.all_companies}
                  </p>
                )}

                <div className="card-links">
                  {f.yc_profile_url && (
                    <a href={f.yc_profile_url} target="_blank" rel="noopener noreferrer">
                      YC Profile
                    </a>
                  )}
                  {f.company_url && (
                    <a href={f.company_url} target="_blank" rel="noopener noreferrer">
                      Company
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {showReviewPage && (
        <div className="review-overlay">
          <div className="review-container">
            <div className="review-header">
              <h2>Review & Edit Generated Emails</h2>
              <button className="modal-close" onClick={() => setShowReviewPage(false)}>×</button>
            </div>

            <div className="review-content">
              <div className="review-stats">
                <p>{generatedEmails.length} new emails • {alreadyContacted.length} already contacted</p>
              </div>

              {alreadyContacted.length > 0 && (
                <div className="already-contacted-section">
                  <h3 className="section-title">Already Contacted ({alreadyContacted.length})</h3>
                  <div className="contacted-list">
                    {alreadyContacted.map((founder, idx) => (
                      <div key={idx} className="contacted-item">
                        <div className="contacted-info">
                          <p className="contacted-name">{founder.founder_name}</p>
                          <p className="contacted-email">{founder.email}</p>
                          {founder.company && <p className="contacted-company">{founder.company}</p>}
                        </div>
                        <span className="badge-contacted">✓ Contacted</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="emails-list">
                {generatedEmails.map((emailData, idx) => (
                  <div key={idx} className="email-card">
                    <div className="email-card-header">
                      <div>
                        <h4 className="founder-name">{emailData.founder_name}</h4>
                        <p className="email-address">{emailData.email}</p>
                        {emailData.company && <p className="company-name">{emailData.company}</p>}
                      </div>
                      <button
                        className="toggle-edit-btn"
                        onClick={() => setEditingEmailId(editingEmailId === idx ? null : idx)}
                      >
                        {editingEmailId === idx ? 'Done Editing' : 'Edit'}
                      </button>
                    </div>

                    {editingEmailId === idx ? (
                      <div className="email-edit-form">
                        <div className="form-group">
                          <label>Subject</label>
                          <input
                            type="text"
                            value={emailData.subject}
                            onChange={(e) => handleUpdateEmail(idx, 'subject', e.target.value)}
                            className="edit-input"
                          />
                        </div>
                        <div className="form-group">
                          <label>Email Body</label>
                          <textarea
                            value={emailData.body}
                            onChange={(e) => handleUpdateEmail(idx, 'body', e.target.value)}
                            className="edit-textarea"
                            rows="8"
                          />
                        </div>
                      </div>
                    ) : (
                      <div className="email-preview">
                        <div className="subject-line">
                          <strong>Subject:</strong> {emailData.subject}
                        </div>
                        <div className="body-preview">
                          <strong>Body:</strong>
                          <p>{emailData.body}</p>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="review-footer">
              <button
                className="btn-cancel"
                onClick={() => setShowReviewPage(false)}
              >
                Back to Edit
              </button>
              <button
                className="btn-send"
                onClick={handleSendEmails}
                disabled={sending}
              >
                {sending ? 'Sending...' : `Send All ${generatedEmails.length} Emails`}
              </button>
            </div>
          </div>
        </div>
      )}

      {showEmailModal && (
        <div className="modal-overlay" onClick={handleCloseEmailModal}>
          <div className="modal-content" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Configure Outreach Email</h2>
              <button className="modal-close" onClick={handleCloseEmailModal}>×</button>
            </div>

            <form onSubmit={handleGenerateEmails} className="email-form">
              <div className="form-group">
                <label htmlFor="campaign_name">Campaign/Product Name</label>
                <input
                  type="text"
                  id="campaign_name"
                  name="campaign_name"
                  value={emailForm.campaign_name}
                  onChange={handleEmailFormChange}
                  placeholder="e.g., Product X Hiring, API Partnership..."
                />
              </div>

              <div className="form-group">
                <label htmlFor="outreach_reason">Why are you reaching out? *</label>
                <textarea
                  id="outreach_reason"
                  name="outreach_reason"
                  value={emailForm.outreach_reason}
                  onChange={handleEmailFormChange}
                  placeholder="e.g., We're hiring for senior developer roles and your YC background interests us..."
                  rows="3"
                  required
                />
              </div>

              <div className="form-row">
                <div className="form-group">
                  <label htmlFor="your_name">Your Name *</label>
                  <input
                    type="text"
                    id="your_name"
                    name="your_name"
                    value={emailForm.your_name}
                    onChange={handleEmailFormChange}
                    required
                  />
                </div>
                <div className="form-group">
                  <label htmlFor="your_title">Your Title</label>
                  <input
                    type="text"
                    id="your_title"
                    name="your_title"
                    value={emailForm.your_title}
                    onChange={handleEmailFormChange}
                    placeholder="e.g., CTO, Founder"
                  />
                </div>
              </div>

              <div className="form-group">
                <label htmlFor="who_you_are">Who You Are / Company Context</label>
                <textarea
                  id="who_you_are"
                  name="who_you_are"
                  value={emailForm.who_you_are}
                  onChange={handleEmailFormChange}
                  placeholder="e.g., We're a Series A startup building AI tools for data analysis..."
                  rows="2"
                />
              </div>

              <div className="form-group">
                <label htmlFor="what_you_offer">What You Offer</label>
                <textarea
                  id="what_you_offer"
                  name="what_you_offer"
                  value={emailForm.what_you_offer}
                  onChange={handleEmailFormChange}
                  placeholder="e.g., Competitive salary, remote work, opportunity to build from scratch..."
                  rows="2"
                />
              </div>

              <div className="form-group">
                <label htmlFor="call_to_action">Call to Action</label>
                <textarea
                  id="call_to_action"
                  name="call_to_action"
                  value={emailForm.call_to_action}
                  onChange={handleEmailFormChange}
                  placeholder="e.g., Let's chat for 15 minutes about this opportunity..."
                  rows="2"
                />
              </div>

              <div className="modal-footer">
                <button type="button" className="btn-cancel" onClick={handleCloseEmailModal}>
                  Cancel
                </button>
                <button type="submit" className="btn-send" disabled={generating || !emailForm.outreach_reason}>
                  {generating ? 'Generating Emails...' : `Generate for ${selectedProfiles.filter(p => p.email).length} Founders`}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}

export default App
