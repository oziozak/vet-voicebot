# transaction_utils.py - Database transaction utilities
"""
Utilities for safe database transaction handling.

When performing operations that involve both external services (Google Calendar)
and the database, we need to be careful about data consistency:

1. If Google succeeds but DB fails -> Data inconsistent
2. If DB succeeds but Google fails -> Data inconsistent

This module provides utilities to handle these scenarios safely.
"""
import logging
from typing import TypeVar, Callable, Any, Optional
from functools import wraps
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

T = TypeVar('T')


class TransactionError(Exception):
    """Exception raised when a transaction fails."""
    def __init__(self, message: str, rollback_performed: bool = False, original_error: Optional[Exception] = None):
        super().__init__(message)
        self.rollback_performed = rollback_performed
        self.original_error = original_error


async def safe_commit(db: AsyncSession, operation_name: str = "database operation") -> bool:
    """
    Safely commit a database transaction with proper error handling.
    
    Args:
        db: The database session
        operation_name: Name of the operation for logging
        
    Returns:
        True if commit succeeded, False otherwise
        
    Note:
        On failure, this function will attempt to rollback the transaction.
    """
    try:
        await db.commit()
        logger.debug(f"Transaction committed successfully: {operation_name}")
        return True
    except Exception as e:
        logger.error(f"Transaction commit failed for {operation_name}: {e}", exc_info=True)
        try:
            await db.rollback()
            logger.info(f"Transaction rolled back: {operation_name}")
        except Exception as rollback_error:
            logger.error(f"Rollback also failed for {operation_name}: {rollback_error}", exc_info=True)
        return False


async def safe_rollback(db: AsyncSession, operation_name: str = "database operation") -> bool:
    """
    Safely rollback a database transaction.
    
    Args:
        db: The database session
        operation_name: Name of the operation for logging
        
    Returns:
        True if rollback succeeded, False otherwise
    """
    try:
        await db.rollback()
        logger.info(f"Transaction rolled back: {operation_name}")
        return True
    except Exception as e:
        logger.error(f"Rollback failed for {operation_name}: {e}", exc_info=True)
        return False


async def execute_with_retry(
    db: AsyncSession,
    operation: Callable[[], T],
    max_retries: int = 3,
    operation_name: str = "database operation"
) -> T:
    """
    Execute a database operation with retry logic.
    
    Args:
        db: The database session
        operation: The async function to execute
        max_retries: Maximum number of retry attempts
        operation_name: Name of the operation for logging
        
    Returns:
        The result of the operation
        
    Raises:
        TransactionError: If all retries fail
    """
    last_error = None
    
    for attempt in range(1, max_retries + 1):
        try:
            result = await operation()
            if attempt > 1:
                logger.info(f"{operation_name} succeeded on attempt {attempt}")
            return result
        except Exception as e:
            last_error = e
            logger.warning(f"{operation_name} failed on attempt {attempt}/{max_retries}: {e}")
            
            # Rollback before retry
            await safe_rollback(db, operation_name)
            
            if attempt == max_retries:
                break
    
    raise TransactionError(
        f"{operation_name} failed after {max_retries} attempts",
        rollback_performed=True,
        original_error=last_error
    )


class DatabaseTransaction:
    """
    Context manager for safe database transactions.
    
    Usage:
        async with DatabaseTransaction(db, "create appointment") as tx:
            # Do database operations
            await db.execute(...)
            # If any exception occurs, transaction is rolled back
        # Transaction is committed on successful exit
    
    For operations involving external services:
        async with DatabaseTransaction(db, "delete appointment", auto_commit=False) as tx:
            # 1. First, prepare the database changes (but don't commit)
            await db.execute(delete_stmt)
            
            # 2. Call external service
            success = await external_service.delete(...)
            
            # 3. If external service succeeded, commit
            if success:
                await tx.commit()
            else:
                await tx.rollback()
    """
    
    def __init__(
        self, 
        db: AsyncSession, 
        operation_name: str = "database operation",
        auto_commit: bool = True
    ):
        self.db = db
        self.operation_name = operation_name
        self.auto_commit = auto_commit
        self._committed = False
        self._rolled_back = False
    
    async def __aenter__(self) -> 'DatabaseTransaction':
        logger.debug(f"Starting transaction: {self.operation_name}")
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> bool:
        if exc_type is not None:
            # Exception occurred, rollback
            logger.error(f"Transaction {self.operation_name} failed with {exc_type.__name__}: {exc_val}")
            await self.rollback()
            return False  # Re-raise the exception
        
        # No exception, auto-commit if enabled
        if self.auto_commit and not self._committed and not self._rolled_back:
            await self.commit()
        
        return False
    
    async def commit(self) -> bool:
        """Explicitly commit the transaction."""
        if self._rolled_back:
            logger.warning(f"Cannot commit {self.operation_name}: already rolled back")
            return False
        
        if self._committed:
            logger.warning(f"Transaction {self.operation_name} already committed")
            return True
        
        success = await safe_commit(self.db, self.operation_name)
        if success:
            self._committed = True
        return success
    
    async def rollback(self) -> bool:
        """Explicitly rollback the transaction."""
        if self._committed:
            logger.warning(f"Cannot rollback {self.operation_name}: already committed")
            return False
        
        if self._rolled_back:
            logger.warning(f"Transaction {self.operation_name} already rolled back")
            return True
        
        success = await safe_rollback(self.db, self.operation_name)
        if success:
            self._rolled_back = True
        return success


# Decorator for transactional functions
def transactional(operation_name: str = "database operation"):
    """
    Decorator to wrap a function in a database transaction.
    
    The decorated function must have a parameter named 'db' of type AsyncSession.
    
    Usage:
        @transactional("create user")
        async def create_user(db: AsyncSession, email: str, name: str):
            user = User(email=email, name=name)
            db.add(user)
            return user
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            # Find the db parameter
            db = kwargs.get('db')
            if db is None:
                # Check positional arguments
                import inspect
                sig = inspect.signature(func)
                params = list(sig.parameters.keys())
                if 'db' in params:
                    idx = params.index('db')
                    if idx < len(args):
                        db = args[idx]
            
            if db is None:
                raise ValueError(f"Function {func.__name__} requires a 'db' parameter")
            
            async with DatabaseTransaction(db, operation_name):
                return await func(*args, **kwargs)
        
        return wrapper
    return decorator
