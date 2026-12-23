import psycopg2


class DatabaseError(Exception):
    """Base exception for database operations."""

    pass


class DatabaseConnectionError(DatabaseError):
    """Raised when connecting to the database fails."""

    pass


class DatabaseAuthenticationError(DatabaseConnectionError):
    """Raised when database authentication fails."""

    pass


class DatabaseTimeoutError(DatabaseConnectionError):
    """Raised when database connection times out or network is unreachable."""

    pass


_DATABASE_TIMEOUT_HINTS = (
    "timeout",
    "timed out",
    "unreachable",
    "could not translate host name",
    "connection refused",
    "0x0000274c",
    "network is unreachable",
    "cannot assign requested address",
    "no route to host",
    "connection timed out",
)


class Database:
    """Handles the PostgreSQL database connection."""

    def __init__(self, database_url: str):
        self.database_url = database_url
        self.connection = None

    def connect(self):
        """Establish a connection to the PostgreSQL database."""
        if not self.database_url:
            raise DatabaseConnectionError("Database URL is required.")

        try:
            self.connection = psycopg2.connect(self.database_url)
            return self.connection
        except psycopg2.OperationalError as e:
            err_msg = str(e)
            err_msg_lower = err_msg.lower()

            if (
                "tenant/user not found" in err_msg_lower
                or "tenant or user not found" in err_msg_lower
            ):
                raise DatabaseAuthenticationError(
                    "Supabase pooler tenant/user not found. Verify the pooler host (aws-0 vs aws-1) and username (postgres.<project_ref>)."
                ) from e
            elif (
                "password authentication failed" in err_msg_lower
                or "tenant/user" in err_msg_lower
                or "authentication failed" in err_msg_lower
            ):
                raise DatabaseAuthenticationError("Authentication failed: invalid database password.") from e
            elif any(hint in err_msg_lower for hint in _DATABASE_TIMEOUT_HINTS):
                raise DatabaseTimeoutError(
                    "Connection timed out or network unreachable."
                ) from e
            else:
                raise DatabaseConnectionError("Database connection failed.") from e
        except Exception as e:
            raise DatabaseConnectionError("Unexpected connection error.") from e

    def close(self):
        """Close the database connection."""
        if self.connection:
            try:
                self.connection.close()
            finally:
                self.connection = None

    def is_connected(self):
        """Check whether the database connection is active."""
        if self.connection is None:
            return False
        try:
            return self.connection.closed == 0
        except Exception:
            return False
