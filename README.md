# AquaPulse Smart Irrigation

A static Vercel-ready irrigation planner. The page loads `irrigation_dataset.csv` for a seven-neighbor irrigation-need estimate and `evaluation_metrics.csv` for the supplied five-fold validation summary. No build step, server, or external package is required.

## Run locally

Open `index.html` through a local web server so the browser can fetch the CSV files. For example, with Python installed:

```sh
python -m http.server 8000
```

Then visit `http://localhost:8000`.

## Deploy to Vercel

Import this repository in Vercel and deploy with the default static settings (no build command and the project root as the output directory). Vercel will serve `index.html` and both CSV files from the project root.

The interactive recommendation is a nearest-neighbor estimate based on the supplied training rows. The evaluation table displays the separately supplied fold metrics; those reported scores are not recomputed by the page.
