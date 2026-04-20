from fastapi import FastAPI

app = FastAPI()

@app.get("/")
def root():
    return {"message": "Hello from FastAPI"}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/db-check")
def db_check():
	with engine.connect() as conn:
		result = conn.execute(text("SELECT version()"))
		return {"postgres_version": result.scalar()}