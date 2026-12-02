'''
Author: WR(captain-wangrun-cn)
Date: 2026-12-01 12:28:27
LastEditors: WR(captain-wangrun-cn)
LastEditTime: 2026-12-01 12:41:15
FilePath: \TuringVM\core\db.py
'''
import sqlite3
from pathlib import Path
from .providers import model


conn = sqlite3.connect(Path(__file__).resolve().parent.parent / "turingvm.db")
c = conn.cursor()

async def init_table():
    """
    Initialize the database tables if they do not exist.
    """
    c.execute('''
        CREATE TABLE IF NOT EXISTS smart_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            reasoning_content TEXT,
            tool_calls TEXT,
            finish_reason TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS agent_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            reasoning_content TEXT,
            tool_calls TEXT,
            finish_reason TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()

async def insert_message(model: str, role: str, content: str, tool_calls: str|None, finish_reason: model.FinishReason = "", reasoning_content: str|None = None):
    """
    Insert a new message into the messages table.
    """
    c.execute(f'''
        INSERT INTO {model}_messages (role, content, reasoning_content, tool_calls, finish_reason)
        VALUES (?, ?, ?, ?, ?)
    ''', (role, content, reasoning_content, tool_calls, finish_reason))
    conn.commit()

async def get_messages(model: str, limit: int | None = None):
    """
    Retrieve messages from the messages table in chronological order.
    If limit is provided, only return the latest 'limit' messages.
    """
    if limit is None:
        c.execute(f'''
            SELECT role, content, reasoning_content, tool_calls, finish_reason, timestamp
            FROM {model}_messages
            ORDER BY id ASC
        ''')
        return c.fetchall()

    c.execute(f'''
        SELECT role, content, reasoning_content, tool_calls, finish_reason, timestamp
        FROM {model}_messages
        ORDER BY id DESC
        LIMIT ?
    ''', (limit,))
    rows = c.fetchall()
    rows.reverse()
    return rows
