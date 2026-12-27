from fastapi import FastAPI  # type: ignore[import-not-found]

app = FastAPI(
    title="COD Reconciliation Desk API",
    version="1.0.0",
)

@app.get("/")
def root() -> dict[str, str]:
    return {"service": "cod-recon-api", "status": "running"}

@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}