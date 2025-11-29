import sqlite3
from datetime import datetime
import secrets
import string
from typing import Optional, List, Dict, Any

class Database:
    def __init__(self, db_name: str = 'ereceipt_bot.db'):
        self.db_name = db_name
        self._init_db()

    def _get_connection(self):
        conn = sqlite3.connect(self.db_name, detect_types=sqlite3.PARSE_DECLTYPES, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        return conn

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            # Users table
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                balance REAL DEFAULT 0.0,
                is_verified INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )''')
            
            # Receipts table
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS receipts (
                receipt_id TEXT PRIMARY KEY,
                creator_id INTEGER,
                amount REAL,
                password TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (creator_id) REFERENCES users (user_id)
            )''')
            
            # Transactions table
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount REAL,
                type TEXT,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )''')
            
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_receipts_creator ON receipts (creator_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_receipts_active ON receipts (is_active)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_transactions_user ON transactions (user_id)')
            
            conn.commit()

    def get_or_create_user(self, user_id: int, username: str = None) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
            user = cursor.fetchone()
            
            if user:
                if username and user['username'] != username:
                    cursor.execute(
                        'UPDATE users SET username = ? WHERE user_id = ?',
                        (username, user_id)
                    )
                    conn.commit()
                    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
                    user = cursor.fetchone()
                return {
                    'user_id': user['user_id'],
                    'username': user['username'],
                    'balance': user['balance'],
                    'is_verified': bool(user['is_verified']),
                    'created_at': user['created_at']
                }
            
            cursor.execute(
                'INSERT INTO users (user_id, username) VALUES (?, ?)',
                (user_id, username)
            )
            conn.commit()
            
            return {
                'user_id': user_id,
                'username': username,
                'balance': 0.0,
                'is_verified': False,
                'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }

    def update_balance(self, user_id: int, amount: float, transaction_type: str, description: str = '') -> bool:
        with self._get_connection() as conn:
            try:
                cursor = conn.cursor()
                cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
                row = cursor.fetchone()
                if not row:
                    return False
                
                current_balance = row['balance'] or 0.0
                new_balance = current_balance + amount
                if new_balance < 0:
                    return False
                
                cursor.execute(
                    'UPDATE users SET balance = ? WHERE user_id = ?',
                    (new_balance, user_id)
                )
                cursor.execute(
                    'INSERT INTO transactions (user_id, amount, type, description) VALUES (?, ?, ?, ?)',
                    (user_id, amount, transaction_type, description)
                )
                
                conn.commit()
                return True
            except Exception as e:
                print(f"Error updating balance: {e}")
                return False

    def create_receipt(self, creator_id: int, amount: float, password: str = None) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            try:
                cursor = conn.cursor()
                receipt_id = self._generate_unique_receipt_id(cursor)
                
                cursor.execute(
                    'INSERT INTO receipts (receipt_id, creator_id, amount, password) VALUES (?, ?, ?, ?)',
                    (receipt_id, creator_id, amount, password)
                )
                
                conn.commit()
                return {
                    'receipt_id': receipt_id,
                    'creator_id': creator_id,
                    'amount': amount,
                    'has_password': password is not None
                }
            except Exception as e:
                print(f"Error creating receipt: {e}")
                return None

    def _generate_unique_receipt_id(self, cursor, retries: int = 5) -> str:
        for _ in range(retries):
            candidate = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
            cursor.execute('SELECT 1 FROM receipts WHERE receipt_id = ?', (candidate,))
            if not cursor.fetchone():
                return candidate
        raise RuntimeError("Failed to generate unique receipt ID after multiple attempts")

    def get_receipt_info(self, receipt_id: str) -> Optional[Dict[str, Any]]:
        """Get receipt information without redeeming it"""
        with self._get_connection() as conn:
            try:
                cursor = conn.cursor()
                
                cursor.execute(
                    'SELECT * FROM receipts WHERE receipt_id = ? AND is_active = 1',
                    (receipt_id,)
                )
                receipt = cursor.fetchone()
                
                if not receipt:
                    return None
                
                receipt_id_db, creator_id, amount, receipt_password, is_active, created_at = receipt
                
                return {
                    'receipt_id': receipt_id_db,
                    'creator_id': creator_id,
                    'amount': amount,
                    'has_password': receipt_password is not None,
                    'created_at': created_at
                }
            except Exception as e:
                print(f"Error getting receipt info: {e}")
                return None

    def redeem_receipt(self, receipt_id: str, password: str = None) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            try:
                cursor = conn.cursor()
                
                # Get receipt details
                cursor.execute(
                    'SELECT * FROM receipts WHERE receipt_id = ? AND is_active = 1',
                    (receipt_id,)
                )
                receipt = cursor.fetchone()
                
                if not receipt:
                    return None  # Receipt not found or already used
                
                receipt_id, creator_id, amount, receipt_password, is_active, created_at = receipt
                
                # Check password if required
                if receipt_password and receipt_password != password:
                    return {'error': 'invalid_password'}
                
                # Mark receipt as used
                cursor.execute(
                    'UPDATE receipts SET is_active = 0 WHERE receipt_id = ?',
                    (receipt_id,)
                )
                
                conn.commit()
                
                return {
                    'receipt_id': receipt_id,
                    'creator_id': creator_id,
                    'amount': amount,
                    'created_at': created_at
                }
                
            except Exception as e:
                print(f"Error redeeming receipt: {e}")
                return None

    def get_user_receipts(self, user_id: int, active_only: bool = True) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            query = '''
                SELECT receipt_id, amount, is_active, created_at,
                       CASE WHEN password IS NOT NULL THEN 1 ELSE 0 END as has_password
                FROM receipts 
                WHERE creator_id = ?
            '''
            params = [user_id]
            
            if active_only:
                query += ' AND is_active = 1'
            
            cursor.execute(query, params)
            
            return [{
                'receipt_id': row[0],
                'amount': row[1],
                'is_active': bool(row[2]),
                'created_at': row[3],
                'has_password': bool(row[4])
            } for row in cursor.fetchall()]
    
    def delete_receipt(self, receipt_id: str, user_id: int) -> Dict[str, Any]:
        """Delete a specific receipt and refund the amount"""
        with self._get_connection() as conn:
            try:
                cursor = conn.cursor()
                
                # Get receipt info
                cursor.execute(
                    'SELECT creator_id, amount, is_active FROM receipts WHERE receipt_id = ?',
                    (receipt_id,)
                )
                receipt = cursor.fetchone()
                
                if not receipt:
                    return {'success': False, 'error': 'not_found'}
                
                creator_id, amount, is_active = receipt
                
                # Check if user is the creator
                if creator_id != user_id:
                    return {'success': False, 'error': 'not_owner'}
                
                # Check if receipt is active
                if not is_active:
                    return {'success': False, 'error': 'already_used'}
                
                # Delete receipt
                cursor.execute('DELETE FROM receipts WHERE receipt_id = ?', (receipt_id,))
                
                # Refund amount to user balance
                cursor.execute(
                    'UPDATE users SET balance = balance + ? WHERE user_id = ?',
                    (amount, user_id)
                )
                
                # Record transaction
                cursor.execute(
                    'INSERT INTO transactions (user_id, amount, type, description) VALUES (?, ?, ?, ?)',
                    (user_id, amount, 'receipt_delete', f'Возврат за удаление чека {receipt_id}')
                )
                
                conn.commit()
                return {'success': True, 'amount': amount}
                
            except Exception as e:
                print(f"Error deleting receipt: {e}")
                return {'success': False, 'error': 'database_error'}
    
    def delete_all_active_receipts(self, user_id: int) -> Dict[str, Any]:
        """Delete all active receipts for a user and refund amounts"""
        with self._get_connection() as conn:
            try:
                cursor = conn.cursor()
                
                # Get all active receipts
                cursor.execute(
                    'SELECT receipt_id, amount FROM receipts WHERE creator_id = ? AND is_active = 1',
                    (user_id,)
                )
                receipts = cursor.fetchall()
                
                if not receipts:
                    return {'success': False, 'error': 'no_receipts'}
                
                # Handle None values in amount
                total_amount = sum(r[1] if r[1] is not None else 0 for r in receipts)
                receipt_count = len(receipts)
                
                # Delete all active receipts
                cursor.execute(
                    'DELETE FROM receipts WHERE creator_id = ? AND is_active = 1',
                    (user_id,)
                )
                
                # Refund total amount to user balance
                if total_amount > 0:
                    cursor.execute(
                        'UPDATE users SET balance = balance + ? WHERE user_id = ?',
                        (total_amount, user_id)
                    )
                    
                    # Record transaction
                    cursor.execute(
                        'INSERT INTO transactions (user_id, amount, type, description) VALUES (?, ?, ?, ?)',
                        (user_id, total_amount, 'receipts_delete_all', f'Возврат за удаление {receipt_count} чеков')
                    )
                
                conn.commit()
                return {
                    'success': True,
                    'amount': total_amount,
                    'count': receipt_count
                }
                
            except Exception as e:
                print(f"Error deleting all receipts: {e}")
                return {'success': False, 'error': 'database_error'}
