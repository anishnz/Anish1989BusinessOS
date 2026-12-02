# FarmConnect showcase (Vercel)

A static page that shows FarmConnect: what it does, a 75-second walkthrough video and phone screens. It uses only made-up test data. It is **not** the working system: Business OS needs Django, PostgreSQL, Redis and background workers, which Vercel does not run.

## Put it on Vercel (about 5 minutes, done by you)

1. Log in to https://vercel.com with your GitHub account (never share your password or tokens with anyone, including Claude).
2. Click **Add New… → Project** and import the GitHub repository `anishnz/Anish1989BusinessOS`.
3. In **Configure Project**:
   - **Root Directory**: `showcase`
   - **Framework Preset**: Other
   - **Build Command**: leave empty; **Output Directory**: leave empty (the folder itself is served).
4. Click **Deploy**. Vercel gives you an address like `https://anish1989-business-os.vercel.app`.
5. Every push to GitHub that changes `showcase/` updates the page by itself.

Optional: add your own domain under **Settings → Domains**.

## Files

- `index.html`: the page (no scripts; works on phones and in dark mode).
- `media/`: the video (`farmconnect-walkthrough.mp4`), its poster and phone screenshots.
- `vercel.json`: safe headers (no framing, no scripts) and caching for the media.
