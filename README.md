# Hockey Schedule (Spordle)

Fetches upcoming games and practices from the Spordle API and generates:
- `index.html` — a clean, mobile-friendly upcoming schedule page (no scores)
- `schedule.ics` — an auto-updatable iCalendar feed for Apple Calendar / Google Calendar

## Local Usage

Set `SPORDLE_API_KEY` and run `test.py`:

```powershell
$env:SPORDLE_API_KEY = "your-api-key"
python test.py
```

## GitHub Pages + Actions Setup

1. Push this repository to a **public** GitHub repository (`main` branch).
2. In your GitHub repo, go to **Settings → Secrets and variables → Actions** and add a repository secret named `SPORDLE_API_KEY`.
3. Go to **Settings → Pages** and set **Source** to **GitHub Actions**.
4. Run **Update Hockey Schedule** from the **Actions** tab (it also runs automatically every 6 hours).

Once deployed, your URLs will be:
- **Web page:** `https://<your-username>.github.io/<repo-name>/`
- **Calendar feed:** `https://<your-username>.github.io/<repo-name>/schedule.ics`
