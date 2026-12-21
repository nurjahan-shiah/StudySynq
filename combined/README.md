# StudySynq combined backend prototype

One FastAPI process serving all 11 microservices plus gateway behavior.
Not pushed to GitHub, not deployed. See ../PLAN.md for the full plan.

Files:
- combined_app.py, route-merging loader, CORS, JWT gate, health routes
- Dockerfile, build context is repo root, expects this folder as combined/
- requirements.txt, union of all service requirements
- render.yaml, one-service blueprint, free or starter plan

To try locally after copying into the repo as combined/:
docker build -f combined/Dockerfile -t studysynq-api .
docker run -p 8000:8000 --env-file .env studysynq-api
curl localhost:8000/health

Env vars needed: see PLAN.md step 3. DATABASE_URL and SECRET_KEY must
match the current deployment for data and sessions to carry over.
