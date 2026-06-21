# Overtime Event Radar — Marketing Command Center

A free-hosted daily marketing and revenue-opportunity tool for **Overtime Sports Bar & Grill** in Battle Mountain, NV.

It scans configured local/community/sports sources, scores opportunities, generates an event-by-event email, creates a poster image for every suggested event, writes matching Facebook/Instagram/TV copy, and saves a simple owner dashboard.

## What it does now

### Daily email
Every day you receive either:

- event sections for all strong opportunities in the next 14 days, or
- **No upcoming events in the next two weeks** when nothing new is found.

Each event section includes:

- event name, source, date/time
- revenue opportunity score
- predicted revenue lift
- conflict / stacking notes
- weather angle
- competitor alert status
- staffing forecast
- food purchasing forecast
- sponsorship/community angle
- influencer/share-partner idea
- attached Facebook poster image
- Facebook post draft
- Instagram story / reel text
- TV screen copy
- Canva/AI flyer prompt
- SMS alert copy

### Dedupe
After an event appears in an email, its ID is saved in:

`data/sent_events.json`

That prevents the same event from showing again the next day.

### Posters
Poster PNG files are generated in:

`output/posters/`

The email embeds each poster inline.

### Dashboard
The same report is saved as:

`output/dashboard.html`

This gives you an owner dashboard you can open from the GitHub Action artifacts or local output.

## Marketing-agency features added

1. Revenue Opportunity Score
2. Predicted revenue lift
3. Competitor monitoring framework
4. Weather impact engine
5. Staffing forecast
6. Food purchasing forecast
7. Slow-day promotion ideas
8. Community sponsorship detector
9. Google review recovery section
10. Local influencer/share partner ideas
11. Optional SMS alert hook
12. Facebook poster generation
13. Instagram story copy
14. TV screen copy
15. Monthly revenue planner
16. Conflict/stacking analyzer
17. Owner dashboard

## Free hosting setup

1. Create a private GitHub repo.
2. Upload this folder.
3. Go to **Settings → Secrets and variables → Actions**.
4. Add these secrets:

```text
EMAIL_TO=your receiving email
EMAIL_FROM=your Gmail sender email
EMAIL_APP_PASSWORD=your Gmail app password
```

Optional SMTP overrides:

```text
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
```

Optional SMS with Twilio:

```text
TWILIO_ACCOUNT_SID=xxx
TWILIO_AUTH_TOKEN=xxx
TWILIO_FROM=+1...
SMS_TO=+1...
```

Then set in `config/settings.yml`:

```yaml
operations:
  enable_sms_alerts: true
  sms_min_score: 85
```

## Competitor monitoring

Competitor monitoring is installed but paused by default to avoid unreliable generic search URLs.

To enable:

1. Add exact public competitor/event URLs in `config/sources.yml` under `competitor_sources`.
2. Add GitHub Action variable or secret:

```text
ENABLE_COMPETITOR_SCAN=1
```

Use exact public pages where possible. Generic Google search URLs are not reliable for automated scans.

## Facebook / Instagram note

Direct Facebook/Instagram scanning and posting require approved Meta permissions. This tool supports public URL watchlists and draft generation. For full automation, connect the Meta Graph API later. Avoid scraping private groups or pages that block automated access.

## Commercial sports / UFC note

For PPV and commercial sports, verify commercial licensing before streaming at the bar. Do not use a personal streaming login for commercial display.

## Running locally

```bash
pip install -r requirements.txt
python main.py
```

If email secrets are missing, the tool saves:

```text
output/report.html
output/dashboard.html
output/posters/
```

## Editing sources

Edit:

```text
config/sources.yml
```

Good sources to add:

- Chamber calendar
- Lander County calendar
- BMHS calendar
- Raceway schedule
- local rodeo/fair/fundraiser pages
- official UFC/ESPN schedules
- public Facebook pages you are allowed to monitor

## Editing business rules

Edit:

```text
config/settings.yml
```

You can change:

- lookahead days
- minimum score
- max events per email
- revenue weights
- staffing/SMS settings
- business location
- Google review link
