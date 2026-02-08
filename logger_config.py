# logger_config.py - Production-ready logging configuration
"""
Logging configuration with:
- Environment-based log levels (DEBUG in dev, INFO in production)
- Structured log format for easier parsing
- Console and file handlers
- Optional log rotation
- PII redaction helpers
"""
import logging
import sys
import os
import re
from logging.handlers import RotatingFileHandler
from typing import Optional


# PII patterns for redaction
_EMAIL_PATTERN = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
_PHONE_PATTERN = re.compile(r'(\+?[0-9]{10,15})')
_TOKEN_PATTERN = re.compile(r'(token["\']?\s*[:=]\s*["\']?)([A-Za-z0-9._-]{20,})(["\']?)', re.IGNORECASE)


def redact_pii(message: str) -> str:
    """
    Redact potentially sensitive information from log messages.
    Used when LOG_REDACT_PII=1 (default in production).
    """
    if not message:
        return message
    
    # Redact emails
    message = _EMAIL_PATTERN.sub('<EMAIL_REDACTED>', message)
    
    # Redact phone numbers (but keep last 4 digits for debugging)
    def phone_replacer(match):
        phone = match.group(1)
        if len(phone) > 4:
            return phone[:2] + '*' * (len(phone) - 4) + phone[-2:]
        return '****'
    message = _PHONE_PATTERN.sub(phone_replacer, message)
    
    # Redact tokens
    message = _TOKEN_PATTERN.sub(r'\1<TOKEN_REDACTED>\3', message)
    
    return message


class PIIRedactingFormatter(logging.Formatter):
    """
    Custom formatter that redacts PII from log messages.
    """
    def __init__(self, fmt: str, datefmt: str, redact: bool = True):
        super().__init__(fmt, datefmt)
        self.redact = redact
    
    def format(self, record: logging.LogRecord) -> str:
        # Format the message first
        formatted = super().format(record)
        
        # Redact PII if enabled
        if self.redact:
            formatted = redact_pii(formatted)
        
        return formatted


def get_log_level() -> int:
    """
    Get log level from environment.
    Defaults to INFO in production, DEBUG in development.
    """
    # Check explicit LOG_LEVEL setting
    level_str = os.getenv('LOG_LEVEL', '').upper()
    if level_str:
        level_map = {
            'DEBUG': logging.DEBUG,
            'INFO': logging.INFO,
            'WARNING': logging.WARNING,
            'WARN': logging.WARNING,
            'ERROR': logging.ERROR,
            'CRITICAL': logging.CRITICAL,
        }
        if level_str in level_map:
            return level_map[level_str]
    
    # Default based on environment
    app_env = os.getenv('APP_ENV', 'development').lower()
    if app_env == 'production':
        return logging.INFO
    elif app_env == 'staging':
        return logging.INFO
    else:
        return logging.DEBUG


def setup_logging(
    log_file: Optional[str] = "app.log",
    max_bytes: int = 10 * 1024 * 1024,  # 10 MB
    backup_count: int = 5,
) -> None:
    """
    Configure logging for the application.
    
    Args:
        log_file: Path to log file (None to disable file logging)
        max_bytes: Maximum size of log file before rotation (default 10MB)
        backup_count: Number of backup files to keep (default 5)
    """
    # Get configuration from environment
    log_level = get_log_level()
    redact_pii = os.getenv('LOG_REDACT_PII', '1') != '0'
    app_env = os.getenv('APP_ENV', 'development').lower()
    
    # Log format - more detailed in development
    if app_env == 'production':
        # Structured format for production (easier to parse)
        log_format = "%(asctime)s - %(levelname)s - [%(name)s] - %(message)s"
    else:
        # More detailed format for development
        log_format = "%(asctime)s - %(levelname)s - [%(name)s] - %(message)s\n%(pathname)s:%(lineno)d"
    
    date_format = "%Y-%m-%d %H:%M:%S"
    
    # Create formatter with PII redaction
    formatter = PIIRedactingFormatter(log_format, date_format, redact=redact_pii)
    
    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    # Remove any existing handlers
    root_logger.handlers = []
    
    # Console handler (always enabled)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # File handler with rotation (if enabled)
    if log_file:
        try:
            file_handler = RotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding='utf-8'
            )
            file_handler.setLevel(log_level)
            file_handler.setFormatter(formatter)
            root_logger.addHandler(file_handler)
        except (OSError, PermissionError) as e:
            # File logging might fail in some environments (e.g., read-only filesystem)
            root_logger.warning(f"Could not set up file logging: {e}")
    
    # Reduce noise from third-party libraries
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    logging.getLogger('asyncio').setLevel(logging.WARNING)
    logging.getLogger('sqlalchemy.engine').setLevel(logging.WARNING)
    logging.getLogger('googleapiclient').setLevel(logging.WARNING)
    logging.getLogger('google.auth').setLevel(logging.WARNING)
    logging.getLogger('openai').setLevel(logging.WARNING)
    logging.getLogger('openai._base_client').setLevel(logging.WARNING)
    logging.getLogger('aiosqlite').setLevel(logging.WARNING)
    
    # Log startup message
    logger = logging.getLogger(__name__)
    logger.info(f"Logging configured: level={logging.getLevelName(log_level)}, "
                f"env={app_env}, pii_redaction={redact_pii}")
    
    print("✅ Logging sistemi başarıyla kuruldu.")


# Convenience function for getting a logger
def get_logger(name: str) -> logging.Logger:
    """Get a logger with the given name."""
    return logging.getLogger(name)
