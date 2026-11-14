# web-app/database.py
import sqlite3
import pandas as pd
from datetime import datetime
from config import DB_FILE 

def get_db_conn():
    """Returns a database connection."""
    return sqlite3.connect(DB_FILE, check_same_thread=False)

def init_db():
    """Creates database tables if they don't exist."""
    conn = get_db_conn()
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS event_log (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, message TEXT NOT NULL)''')
    cursor.execute('''CREATE TABLE IF NOT EXISTS graph_points (id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, position REAL NOT NULL, rate REAL NOT NULL)''')
    conn.commit()
    conn.close()

def add_log(message: str):
    """Adds a log message to the database."""
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    log_entry_console = f"{ts} - {message}"
    print(log_entry_console) # Also print to console
    try:
        conn = get_db_conn()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO event_log (message) VALUES (?)", (message,))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"DATABASE ERROR in add_log: {e}")

def get_logs(limit: int = 100) -> list[tuple[str, str]]:
    """Fetches logs with timestamp formatted as JST (+9 hours)."""
    try:
        conn = get_db_conn()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT strftime('%Y-%m-%d %H:%M:%S', timestamp, '+9 hours'), message
            FROM event_log
            ORDER BY id DESC
            LIMIT ?
        """, (limit,))
        logs = cursor.fetchall() 
        conn.close()
        return logs
    except Exception as e:
        print(f"DATABASE ERROR in get_logs: {e}")
        return []

def add_graph_point(position: float, rate: float):
    """Adds a graph data point to the database."""
    try:
        conn = get_db_conn()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO graph_points (position, rate) VALUES (?, ?)", (position, rate))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"DATABASE ERROR in add_graph_point: {e}")

def remove_last_graph_point():
    """Removes the most recent graph point from the database."""
    try:
        conn = get_db_conn()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM graph_points WHERE id = (SELECT MAX(id) FROM graph_points)")
        conn.commit()
        conn.close()
    except Exception as e:
         print(f"DATABASE ERROR in remove_last_graph_point: {e}")

def clear_graph_points():
    """Removes all graph points from the database."""
    try:
        conn = get_db_conn()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM graph_points")
        conn.commit()
        conn.close()
    except Exception as e:
         print(f"DATABASE ERROR in clear_graph_points: {e}")

def get_graph_points() -> pd.DataFrame:
    """Fetches graph points and adds a 1-based row number, ensuring numeric dtypes."""
    try:
        conn = get_db_conn()
        df = pd.read_sql_query("SELECT position, rate FROM graph_points ORDER BY id ASC", conn)
        conn.close()
        
        if df.empty:
            df = pd.DataFrame(columns=['row_num', 'position', 'rate'])
        else:
            df.reset_index(inplace=True)
            df['row_num'] = df.index + 1
            df = df[['row_num', 'position', 'rate']]
        
        df['row_num'] = pd.to_numeric(df['row_num'], errors='coerce').fillna(0).astype('int64')
        df['position'] = pd.to_numeric(df['position'], errors='coerce').fillna(0).astype('float64')
        df['rate'] = pd.to_numeric(df['rate'], errors='coerce').fillna(0).astype('float64')
        return df

    except Exception as e:
        print(f"DATABASE ERROR in get_graph_points: {e}")
        return pd.DataFrame(columns=['row_num', 'position', 'rate']).astype({
            'row_num': 'int64', 'position': 'float64', 'rate': 'float64'
        })
