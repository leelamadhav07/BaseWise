from typing import Optional
from basewise.database import Database


class DatabaseService:
    """ Handles database connection operations. """

    def connect(self, database_url: Optional[str] = None):
        """ Test and establish a database connection using the exact supplied URL. """
        if not database_url:
            raise ValueError("Database URL is required. Connect a PostgreSQL database first.")

        url = database_url.strip().strip("'\"")
        database = Database(url)
        database.connect()
        return database