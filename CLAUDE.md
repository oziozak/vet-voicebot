# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Vionera is an AI-powered veterinary clinic voice assistant and appointment management system. It uses LangChain with GPT-4o to handle phone calls via Vapi, managing appointments, answering pricing questions, and querying a knowledge base.

## Commands

### Development
```bash
pip install -r requirements.txt     # Install dependencies
uvicorn main:app --reload           # Run with auto-reload (port 8000)
python main.py                      # Direct execution
python agent.py                     # Interactive agent REPL for testing
```

### Testing
```bash
pytest -q                           # Run all tests
pytest tests/test_file.py -v        # Run specific test file
pytest -k test_name                 # Run tests matching pattern
```

### Database
```bash
alembic upgrade head                # Apply migrations
alembic revision --autogenerate -m "description"  # Create migration
python migrate.py                   # Seed initial data
```

### Production
```bash
docker build -t vionera:latest .
gunicorn main:app --worker-class uvicorn.workers.UvicornWorker --workers 4
```

## Architecture

### Request Flow (Voice Call)
1. Caller dials → Vapi sends webhook to `/voice/message`
2. `api/routers/voice.py` extracts transcript
3. `LangChainAgent.run()` (agent.py) processes with GPT-4o
4. Agent selects and executes tools from `tools/` directory
5. Tools interact with DB, Google Calendar, Twilio
6. Response returned to Vapi for text-to-speech

### Key Directories
- `api/routers/` - FastAPI endpoints (voice.py, dashboard.py, clinics.py, router_auth.py)
- `services/` - Business logic (appointment_service.py, google_calendar_client.py)
- `tools/` - LangChain agent tools (appointments.py, pricing.py, knowledge.py, misc.py)
- `prompts/` - System prompts for the LLM agent
- `scripts/` - Database setup and management utilities
- `alembic/` - Database migrations

### Core Files
- `main.py` - FastAPI app initialization with lifespan events
- `agent.py` - LangChainAgent class wrapping GPT-4o with tools
- `database.py` - SQLAlchemy models (User, Clinic, Pet, Appointment, etc.)
- `settings.py` - Environment-based configuration
- `schemas.py` - Pydantic models and ClinicCtx for multi-tenancy

### Multi-Tenant Pattern
Clinic isolation via `clinic_id` foreign key on models. Request context includes `X-Clinic-Slug` header, managed through `context.py` contextvars.

## Tech Stack
- **Framework**: FastAPI + Uvicorn (async throughout)
- **AI/LLM**: LangChain 0.3.27 + OpenAI GPT-4o
- **Database**: PostgreSQL (prod) / SQLite (dev) with SQLAlchemy + Alembic
- **Vector DB**: ChromaDB for RAG knowledge base
- **Voice**: Vapi webhooks + Google Cloud TTS
- **SMS**: Twilio
- **Auth**: FastAPI-Users with JWT + Google OAuth
- **NLP**: zemberek-python for Turkish morphological analysis

## Environment Configuration

Critical variables (see `.env.example`):
- `SECRET_KEY` - JWT signing (min 32 chars)
- `OPENAI_API_KEY` - GPT-4o access
- `APP_ENV` - "production" / "staging" / "development"
- `DATABASE_URL` - PostgreSQL or SQLite connection string

Feature flags: `IDEMPOTENCY_ENABLED`, `SEND_TRANSACTIONAL_SMS`, `SLOT_CACHE_ENABLED`, `LOG_REDACT_PII`

## Testing Notes

Tests use in-memory SQLite via `conftest.py` fixtures. Key fixtures:
- `db_session` - Isolated async DB session
- `override_fastapi_db_dep` - FastAPI dependency override for testing

## Production Deployment Checklist

### Security (CRITICAL)
- [ ] Regenerate ALL API keys/secrets (OpenAI, Twilio, Google OAuth, SendGrid, Verimor)
- [ ] Remove `.env` from git history: `git filter-repo --path .env --invert-paths`
- [ ] Set `TWILIO_VERIFY_SIGNATURE=True`
- [ ] Generate new `SECRET_KEY`: `python -c "import secrets; print(secrets.token_urlsafe(32))"`
- [ ] Verify `ALLOWED_ORIGINS` is not `*`

### Configuration
- [ ] Set `APP_ENV=production`
- [ ] Set `DEBUG=false`
- [ ] Configure PostgreSQL connection string
- [ ] Switch rate limiting to Redis: `storage_uri="redis://your-redis:6379"`

### Database
- [ ] Run migrations: `alembic upgrade head`
- [ ] Set up automated backups
- [ ] Verify connection pool settings for expected load

### Integrations
- [ ] Test Google Calendar credentials and connectivity
- [ ] Verify Vapi webhook integration
- [ ] Test SMS delivery (Twilio/Verimor)
- [ ] Test email delivery (SendGrid)

### Monitoring
- [ ] Configure Sentry for error tracking
- [ ] Set up APM (OpenTelemetry)
- [ ] Add security headers middleware

## Known Technical Debt
- In-memory rate limiting needs Redis for horizontal scaling
- Superadmin dashboard has incomplete call log metrics (TODOs)
- Background task errors could have better retry logic
