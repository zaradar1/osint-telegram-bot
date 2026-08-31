#!/usr/bin/env python3
import os
import json
import uuid
import threading
import time
import requests
import re
import tempfile
import http.server
import socketserver
from datetime import datetime, timedelta
import telebot
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

BOT_TOKEN = os.environ.get("TG_BOT_TOKEN",  "8898235532:AAENsWUXYm_8XhiAY-cQPJh5ePrZeumGqUI").strip()


if not BOT_TOKEN:
    raise RuntimeError("TG_BOT_TOKEN is required")


# ── OSINT BOT ENGINE ─────────────────────────────────────────────────────────

class OSINTBot:
    def __init__(self, api_url="https://info.apikendra.cc/search/any", data_dir="osint_data"):
        self.api_url = api_url
        self.min_query_length = 3
        self.data_dir = data_dir
        self.users_file = os.path.join(data_dir, "users.json")
        self.broadcasts_file = os.path.join(data_dir, "broadcasts.json")
        self.searches_file = os.path.join(data_dir, "searches.json")
        self.results_dir = os.path.join(data_dir, "results")
        
        # Create data directory if it doesn't exist
        if not os.path.exists(data_dir):
            os.makedirs(data_dir)
            
        if not os.path.exists(self.results_dir):
            os.makedirs(self.results_dir)
        
        # Initialize files if they don't exist
        self._initialize_files()
        
        # Start background thread for periodic tasks
        self.running = True
        self.background_thread = threading.Thread(target=self._background_tasks)
        self.background_thread.daemon = True
        self.background_thread.start()
    
    def _initialize_files(self):
        """Initialize all data files if they don't exist"""
        if not os.path.exists(self.users_file):
            with open(self.users_file, 'w') as f:
                json.dump({}, f)
        
        if not os.path.exists(self.broadcasts_file):
            with open(self.broadcasts_file, 'w') as f:
                json.dump([], f)
                
        if not os.path.exists(self.searches_file):
            with open(self.searches_file, 'w') as f:
                json.dump([], f)
    
    def _background_tasks(self):
        """Background tasks for maintenance"""
        while self.running:
            # Clean up old files daily
            self._cleanup_old_files()
            time.sleep(86400)  # Sleep for 24 hours
    
    def _cleanup_old_files(self):
        """Clean up files older than 30 days"""
        now = time.time()
        for filename in os.listdir(self.data_dir):
            if filename.endswith('.json') and filename not in ['users.json', 'broadcasts.json', 'searches.json']:
                filepath = os.path.join(self.data_dir, filename)
                if os.path.isfile(filepath):
                    file_age = now - os.path.getmtime(filepath)
                    if file_age > 30 * 86400:  # 30 days in seconds
                        os.remove(filepath)
                        
        # Clean up saved results older than 7 days
        if os.path.exists(self.results_dir):
            for filename in os.listdir(self.results_dir):
                if filename.endswith('.json'):
                    filepath = os.path.join(self.results_dir, filename)
                    if os.path.isfile(filepath):
                        file_age = now - os.path.getmtime(filepath)
                        if file_age > 7 * 86400:  # 7 days in seconds
                            os.remove(filepath)
    
    def _load_json(self, filepath):
        """Load JSON data from file"""
        with open(filepath, 'r') as f:
            return json.load(f)
    
    def _save_json(self, filepath, data):
        """Save JSON data to file"""
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)
    
    def register_user(self, name, contact=None):
        """Register a new user or get existing user ID"""
        users = self._load_json(self.users_file)
        
        # Check if user already exists
        for user_id, user_data in users.items():
            if user_data['name'].lower() == name.lower():
                # Update last login
                users[user_id]['last_login'] = datetime.now().isoformat()
                self._save_json(self.users_file, users)
                return user_id
        
        # Determine role: make first user admin, others user
        has_admin = any(u.get('role') == 'admin' for u in users.values())
        role = 'admin' if not has_admin else 'user'
        
        # Create new user
        user_id = str(uuid.uuid4())
        users[user_id] = {
            'name': name,
            'contact': contact,
            'created_at': datetime.now().isoformat(),
            'last_login': datetime.now().isoformat(),
            'searches': 0,
            'role': role
        }
        
        self._save_json(self.users_file, users)
        return user_id

    def is_admin(self, user_id):
        """Check if user has admin role"""
        users = self._load_json(self.users_file)
        if user_id in users:
            # Bootstrapping fallback: if there are no admins at all, promote this user
            has_admin = any(u.get('role') == 'admin' for u in users.values())
            if not has_admin:
                users[user_id]['role'] = 'admin'
                self._save_json(self.users_file, users)
                return True
            return users[user_id].get('role') == 'admin'
        return False

    def set_user_role(self, user_id, role):
        """Set role for a specific user"""
        users = self._load_json(self.users_file)
        if user_id in users:
            users[user_id]['role'] = role
            self._save_json(self.users_file, users)
            return True
        return False
    
    def search(self, query, user_id=None):
        """Search for information using the API"""
        if len(query) < self.min_query_length:
            return {
                "status": "error",
                "message": f"Query must be at least {self.min_query_length} characters long"
            }
        
        try:
            params = {"q": query}
            response = requests.get(self.api_url, params=params)
            response.raise_for_status()
            result = response.json()
            
            # Update user search count if user_id is provided
            if user_id:
                users = self._load_json(self.users_file)
                if user_id in users:
                    users[user_id]['searches'] += 1
                    users[user_id]['last_login'] = datetime.now().isoformat()
                    self._save_json(self.users_file, users)
                
                # Log the search
                searches = self._load_json(self.searches_file)
                search_record = {
                    "id": str(uuid.uuid4()),
                    "user_id": user_id,
                    "query": query,
                    "timestamp": datetime.now().isoformat(),
                    "result_count": result.get("count", 0)
                }
                searches.append(search_record)
                self._save_json(self.searches_file, searches)
            
            # Save search results to a file for downloading
            if result.get("status") == "success" and result.get("count", 0) > 0:
                search_id = str(uuid.uuid4())
                result_path = os.path.join(self.results_dir, f"{search_id}.json")
                self._save_json(result_path, result)
                
                final_result = self._handle_bulky_data(result, query, user_id)
                final_result["search_id"] = search_id
                return final_result
            
            return result
        except requests.exceptions.RequestException as e:
            # Safely report connection or server errors without exposing URL path or parameters
            if e.response is not None:
                err_msg = f"{e.response.status_code} {e.response.reason}"
            else:
                err_type = type(e).__name__
                if "timeout" in str(e).lower():
                    err_msg = "Request timed out"
                elif "connection" in str(e).lower():
                    err_msg = "Failed to establish connection to the server"
                else:
                    err_msg = f"Network communication error ({err_type})"
            return {
                "status": "error",
                "message": f"API request failed: {err_msg}"
            }
    
    def _handle_bulky_data(self, data, query, user_id):
        """Handle bulky data by saving to file and returning reference"""
        if data.get("count", 0) > 5:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"search_{timestamp}_{user_id[:8] if user_id else 'unknown'}.json"
            filepath = os.path.join(self.data_dir, filename)
            
            self._save_json(filepath, data)
            
            summary = {
                "status": "success",
                "message": "Large dataset saved to file",
                "count": data.get("count", 0),
                "file": filepath,
                "sample": data.get("data", [])[:3]
            }
            return summary
        
        return data
    
    def format_output(self, data):
        """Format the API response for better readability"""
        if data.get("status") != "success":
            return f"Error: {data.get('message', 'Unknown error')}"
        
        # Check if data was saved to file
        if "file" in data:
            output = f"Found {data.get('count', 0)} record(s).\n"
            output += f"Large dataset saved to: {data.get('file')}\n\n"
            output += "Sample records:\n\n"
            
            for i, record in enumerate(data.get("sample", []), 1):
                output += f"Record {i}:\n"
                output += f"  Name: {record.get('name', 'N/A')}\n"
                output += f"  Father's Name: {record.get('fname', 'N/A')}\n"
                output += f"  Mobile: {record.get('mobile', 'N/A')}\n"
                output += f"  Alternate: {record.get('alt', 'N/A')}\n"
                output += f"  Address: {record.get('address', 'N/A')}\n"
                output += f"  Circle: {record.get('circle', 'N/A')}\n"
                output += f"  Email: {record.get('email', 'N/A')}\n\n"
            
            return output
        
        count = data.get("count", 0)
        if count == 0:
            return "No records found."
        
        output = f"Found {count} record(s):\n\n"
        
        for i, record in enumerate(data.get("data", []), 1):
            output += f"Record {i}:\n"
            output += f"  Name: {record.get('name', 'N/A')}\n"
            output += f"  Father's Name: {record.get('fname', 'N/A')}\n"
            output += f"  Mobile: {record.get('mobile', 'N/A')}\n"
            output += f"  Alternate: {record.get('alt', 'N/A')}\n"
            output += f"  Address: {record.get('address', 'N/A')}\n"
            output += f"  Circle: {record.get('circle', 'N/A')}\n"
            output += f"  Email: {record.get('email', 'N/A')}\n\n"
        
        return output
    
    def create_broadcast(self, user_id, message):
        """Create a broadcast message"""
        users = self._load_json(self.users_file)
        
        if user_id not in users:
            return {
                "status": "error",
                "message": "User not found"
            }
        
        if users[user_id].get('role') != 'admin':
            return {
                "status": "error",
                "message": "Access Denied: Only admins can create broadcasts"
            }
        
        broadcasts = self._load_json(self.broadcasts_file)
        
        new_broadcast = {
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "user_name": users[user_id]['name'],
            "message": message,
            "created_at": datetime.now().isoformat(),
            "expires_at": (datetime.now() + timedelta(days=7)).isoformat()
        }
        
        broadcasts.append(new_broadcast)
        self._save_json(self.broadcasts_file, broadcasts)
        
        return {
            "status": "success",
            "message": "Broadcast created successfully",
            "broadcast_id": new_broadcast["id"]
        }
    
    def get_broadcasts(self, limit=10, active_only=True):
        """Get recent broadcasts"""
        broadcasts = self._load_json(self.broadcasts_file)
        now = datetime.now().isoformat()
        
        if active_only:
            broadcasts = [b for b in broadcasts if b.get('expires_at', now) > now]
        
        sorted_broadcasts = sorted(broadcasts, key=lambda x: x.get('created_at', ''), reverse=True)
        return sorted_broadcasts[:limit]
    
    def get_user_stats(self, user_id):
        """Get statistics for a specific user"""
        users = self._load_json(self.users_file)
        searches = self._load_json(self.searches_file)
        
        if user_id not in users:
            return {
                "status": "error",
                "message": "User not found"
            }
        
        user_data = users[user_id]
        user_searches = [s for s in searches if s.get('user_id') == user_id]
        
        total_searches = len(user_searches)
        today = datetime.now().date().isoformat()
        today_searches = len([s for s in user_searches if s.get('timestamp', '').startswith(today)])
        
        recent_searches = sorted(user_searches, key=lambda x: x.get('timestamp', ''), reverse=True)[:5]
        
        return {
            "status": "success",
            "user": {
                "id": user_id,
                "name": user_data.get('name'),
                "contact": user_data.get('contact'),
                "created_at": user_data.get('created_at'),
                "last_login": user_data.get('last_login'),
                "total_searches": total_searches,
                "today_searches": today_searches,
                "recent_searches": recent_searches
            }
        }
    
    def get_all_users(self):
        """Get all registered users"""
        users = self._load_json(self.users_file)
        return {
            "status": "success",
            "count": len(users),
            "users": [
                {
                    "id": user_id,
                    "name": user_data.get('name'),
                    "contact": user_data.get('contact'),
                    "created_at": user_data.get('created_at'),
                    "last_login": user_data.get('last_login'),
                    "searches": user_data.get('searches', 0)
                }
                for user_id, user_data in users.items()
            ]
        }
    
    def delete_user(self, user_id):
        """Delete a user and their associated data"""
        users = self._load_json(self.users_file)
        searches = self._load_json(self.searches_file)
        broadcasts = self._load_json(self.broadcasts_file)
        
        if user_id not in users:
            return {
                "status": "error",
                "message": "User not found"
            }
        
        user_name = users[user_id]['name']
        del users[user_id]
        self._save_json(self.users_file, users)
        
        searches = [s for s in searches if s.get('user_id') != user_id]
        self._save_json(self.searches_file, searches)
        
        broadcasts = [b for b in broadcasts if b.get('user_id') != user_id]
        self._save_json(self.broadcasts_file, broadcasts)
        
        return {
            "status": "success",
            "message": f"User {user_name} and all associated data deleted successfully"
        }

    def get_formatted_txt(self, search_id):
        """Load saved search results and format them as readable text"""
        result_path = os.path.join(self.results_dir, f"{search_id}.json")
        if not os.path.exists(result_path):
            return None, "Results file not found or expired."
            
        try:
            data = self._load_json(result_path)
            records = data.get("data", [])
            count = data.get("count", 0)
            
            output = f"TG Channel: https://t.me/+0vtX8XBL9cBkZjA1\n\n"
            output += f"OSINT Search Results\n"
            output += f"Total Records Found: {count}\n"
            output += f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            output += "="*50 + "\n\n"
            
            for i, record in enumerate(records, 1):
                output += f"Record {i}:\n"
                output += f"  Name: {record.get('name', 'N/A')}\n"
                output += f"  Father's Name: {record.get('fname', 'N/A')}\n"
                output += f"  Mobile: {record.get('mobile', 'N/A')}\n"
                output += f"  Alternate: {record.get('alt', 'N/A')}\n"
                output += f"  Address: {record.get('address', 'N/A')}\n"
                output += f"  Circle: {record.get('circle', 'N/A')}\n"
                output += f"  Email: {record.get('email', 'N/A')}\n"
                output += "-"*30 + "\n"
                
            output += f"\nTG Channel: https://t.me/+0vtX8XBL9cBkZjA1\n"
            return output, None
        except Exception as e:
            return None, str(e)


# ── TELEGRAM BOT INTERFACE ───────────────────────────────────────────────────

bot = telebot.TeleBot(BOT_TOKEN, threaded=True, num_threads=4)
osint = OSINTBot()

# Parse admin credentials from environment
ADMIN_IDS = [x.strip() for x in os.environ.get("TG_ADMIN_IDS", "").split(",") if x.strip()]
ADMIN_USERNAMES = [x.strip().lower().lstrip('@') for x in os.environ.get("TG_ADMIN_USERNAMES", "").split(",") if x.strip()]

# Cache bot username at startup
BOT_USER = None
BOT_USERNAME = ""
try:
    BOT_USER = bot.get_me()
    BOT_USERNAME = BOT_USER.username.lower()
except Exception as e:
    print(f"Warning: Could not fetch bot info: {e}")

# Store user context
user_context = {}

def check_user_registered(message):
    """Ensure user is registered in context and database"""
    tg_id = str(message.from_user.id)
    if tg_id not in user_context:
        user_name = message.from_user.first_name or "User"
        registered_id = osint.register_user(user_name, message.from_user.username)
        user_context[tg_id] = {'osint_id': registered_id, 'name': user_name}
    return user_context[tg_id]['osint_id']

def is_user_admin(message):
    """Check if the sender is an admin"""
    tg_id = str(message.from_user.id)
    username = (message.from_user.username or "").lower().lstrip('@')
    
    osint_user_id = check_user_registered(message)
    
    # Check environment variable list
    if tg_id in ADMIN_IDS or (username and username in ADMIN_USERNAMES):
        if not osint.is_admin(osint_user_id):
            osint.set_user_role(osint_user_id, 'admin')
        return True
        
    # Check DB role
    return osint.is_admin(osint_user_id)

def send_search_results(chat_id, status_msg, result, output):
    """Helper to format and send search results with optional inline download button"""
    markup = None
    if result.get("search_id"):
        markup = telebot.types.InlineKeyboardMarkup()
        btn = telebot.types.InlineKeyboardButton("📥 Download Full Data", callback_data=f"dl_{result['search_id']}")
        markup.add(btn)
        
    if len(output) > 4000:
        chunks = [output[i:i+4000] for i in range(0, len(output), 4000)]
        # Edit the status message with first chunk
        bot.edit_message_text(chunks[0], chat_id, status_msg.message_id, parse_mode='HTML')
        # Send subsequent chunks except the last one
        for chunk in chunks[1:-1]:
            bot.send_message(chat_id, chunk, parse_mode='HTML', reply_to_message_id=status_msg.message_id)
        # Send the final chunk with the download button
        bot.send_message(chat_id, chunks[-1], parse_mode='HTML', reply_to_message_id=status_msg.message_id, reply_markup=markup)
    else:
        bot.edit_message_text(output, chat_id, status_msg.message_id, parse_mode='HTML', reply_markup=markup)


@bot.message_handler(commands=['start', 'help'])
def handle_start(message):
    """Start command"""
    user_id = str(message.from_user.id)
    user_name = message.from_user.first_name or "User"
    
    # Auto-register user
    registered_id = osint.register_user(user_name, message.from_user.username)
    user_context[user_id] = {'osint_id': registered_id, 'name': user_name}
    
    help_text = """
<b>🔍 OSINT Bot - Telegram Edition</b>

<b>Commands:</b>
/search &lt;query&gt; - Search for information
/stats - Show your statistics
/help - Show this help message

<b>Admin Commands:</b>
/users - List all registered users
/broadcasts - View recent broadcasts
/broadcast &lt;message&gt; - Send a broadcast message

<b>Usage:</b>
Simply type /search followed by your query
Minimum 3 characters required

<b>Example:</b>
/search John Doe
"""
    bot.reply_to(message, help_text, parse_mode='HTML')


@bot.message_handler(commands=['search'])
def handle_search(message):
    """Handle search command"""
    user_id = str(message.from_user.id)
    check_user_registered(message)
    
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        bot.reply_to(message, "Usage: /search &lt;query&gt;\n\nExample: /search John Doe", parse_mode='HTML')
        return
    
    query = args[1]
    osint_user_id = user_context[user_id]['osint_id']
    status_msg = bot.reply_to(message, "🔍 Searching...")
    
    try:
        result = osint.search(query, osint_user_id)
        
        if result.get("status") == "success":
            count = result.get("count", 0)
            
            if count == 0:
                output = "❌ No records found."
                bot.edit_message_text(output, message.chat.id, status_msg.message_id)
                return
            
            if "file" in result:
                output = f"✅ Found {count} record(s)\n\n"
                output += f"📁 Large dataset saved\n\n"
                output += "📋 Sample records:\n\n"
                
                sample = result.get("sample", [])[:3]
                for i, record in enumerate(sample, 1):
                    output += f"<b>Record {i}:</b>\n"
                    output += f"👤 Name: {record.get('name', 'N/A')}\n"
                    output += f"👨 Father: {record.get('fname', 'N/A')}\n"
                    output += f"📱 Mobile: {record.get('mobile', 'N/A')}\n"
                    output += f"📲 Alt: {record.get('alt', 'N/A')}\n"
                    output += f"🏠 Address: {record.get('address', 'N/A')}\n"
                    output += f"🏘️ Circle: {record.get('circle', 'N/A')}\n"
                    output += f"📧 Email: {record.get('email', 'N/A')}\n\n"
            else:
                output = f"✅ Found {count} record(s):\n\n"
                
                data = result.get("data", [])
                for i, record in enumerate(data, 1):
                    output += f"<b>Record {i}:</b>\n"
                    output += f"👤 Name: {record.get('name', 'N/A')}\n"
                    output += f"👨 Father: {record.get('fname', 'N/A')}\n"
                    output += f"📱 Mobile: {record.get('mobile', 'N/A')}\n"
                    output += f"📲 Alt: {record.get('alt', 'N/A')}\n"
                    output += f"🏠 Address: {record.get('address', 'N/A')}\n"
                    output += f"🏘️ Circle: {record.get('circle', 'N/A')}\n"
                    output += f"📧 Email: {record.get('email', 'N/A')}\n\n"
            
            send_search_results(message.chat.id, status_msg, result, output)
        else:
            error_msg = f"❌ Error: {result.get('message', 'Unknown error')}"
            bot.edit_message_text(error_msg, message.chat.id, status_msg.message_id)
            
    except Exception as e:
        bot.edit_message_text(f"❌ Error: {str(e)}", message.chat.id, status_msg.message_id)


@bot.message_handler(commands=['stats'])
def handle_stats(message):
    """Show user statistics"""
    user_id = str(message.from_user.id)
    check_user_registered(message)
    
    osint_user_id = user_context[user_id]['osint_id']
    stats = osint.get_user_stats(osint_user_id)
    
    if stats.get("status") == "success":
        user = stats.get("user", {})
        output = f"<b>📊 Statistics for {user.get('name')}</b>\n\n"
        output += f"👤 User ID: <code>{user.get('id', '')[:8]}...</code>\n"
        output += f"🔍 Total Searches: <b>{user.get('total_searches', 0)}</b>\n"
        output += f"📅 Today's Searches: <b>{user.get('today_searches', 0)}</b>\n"
        output += f"📝 Member Since: <b>{user.get('created_at', '')[:10]}</b>\n"
        output += f"🕐 Last Login: <b>{user.get('last_login', '')[:10]}</b>\n\n"
        
        recent = user.get('recent_searches', [])
        if recent:
            output += "<b>Recent Searches:</b>\n"
            for search in recent:
                output += f"  • {search.get('query')} - {search.get('timestamp', '')[:10]}\n"
        
        bot.reply_to(message, output, parse_mode='HTML')
    else:
        bot.reply_to(message, f"❌ Error: {stats.get('message', 'Unknown error')}")


@bot.message_handler(commands=['users'])
def handle_users(message):
    """List all registered users"""
    if not is_user_admin(message):
        bot.reply_to(message, "❌ Access Denied: Admin permission required.")
        return
        
    users_data = osint.get_all_users()
    
    if users_data.get("status") == "success":
        count = users_data.get('count', 0)
        output = f"<b>👥 Registered Users ({count})</b>\n\n"
        
        for user in users_data.get('users', []):
            output += f"👤 {user.get('name')}\n"
            output += f"   ID: <code>{user.get('id', '')[:8]}...</code>\n"
            output += f"   Searches: {user.get('searches', 0)}\n"
            output += f"   Member Since: {user.get('created_at', '')[:10]}\n\n"
        
        if len(output) > 4000:
            chunks = [output[i:i+4000] for i in range(0, len(output), 4000)]
            first_msg = bot.reply_to(message, chunks[0], parse_mode='HTML')
            for chunk in chunks[1:]:
                bot.send_message(message.chat.id, chunk, parse_mode='HTML', reply_to_message_id=first_msg.message_id)
        else:
            bot.reply_to(message, output, parse_mode='HTML')
    else:
        bot.reply_to(message, f"❌ Error: {users_data.get('message', 'Unknown error')}")


@bot.message_handler(commands=['broadcasts'])
def handle_broadcasts(message):
    """Show recent broadcasts"""
    if not is_user_admin(message):
        bot.reply_to(message, "❌ Access Denied: Admin permission required.")
        return
        
    broadcasts = osint.get_broadcasts()
    
    if not broadcasts:
        bot.reply_to(message, "📭 No broadcasts found")
        return
    
    output = "<b>📢 Recent Broadcasts</b>\n\n"
    
    for broadcast in broadcasts:
        output += f"<b>From:</b> {broadcast.get('user_name')}\n"
        output += f"<b>Date:</b> {broadcast.get('created_at', '')[:10]}\n"
        output += f"<b>Message:</b> {broadcast.get('message')}\n\n"
        
    if len(output) > 4000:
        chunks = [output[i:i+4000] for i in range(0, len(output), 4000)]
        first_msg = bot.reply_to(message, chunks[0], parse_mode='HTML')
        for chunk in chunks[1:]:
            bot.send_message(message.chat.id, chunk, parse_mode='HTML', reply_to_message_id=first_msg.message_id)
    else:
        bot.reply_to(message, output, parse_mode='HTML')


@bot.message_handler(commands=['broadcast'])
def handle_broadcast(message):
    """Create a broadcast message"""
    if not is_user_admin(message):
        bot.reply_to(message, "❌ Access Denied: Admin permission required.")
        return
    
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        bot.reply_to(message, "Usage: /broadcast &lt;message&gt;", parse_mode='HTML')
        return
    
    broadcast_msg = args[1]
    user_id = str(message.from_user.id)
    osint_user_id = user_context[user_id]['osint_id']
    
    result = osint.create_broadcast(osint_user_id, broadcast_msg)
    
    if result.get("status") == "success":
        output = f"✅ Broadcast sent!\n\nID: <code>{result.get('broadcast_id', '')[:8]}...</code>"
        bot.reply_to(message, output, parse_mode='HTML')
    else:
        bot.reply_to(message, f"❌ Error: {result.get('message', 'Unknown error')}")


@bot.callback_query_handler(func=lambda call: call.data.startswith('dl_'))
def handle_download_callback(call):
    """Handle download request for full search results"""
    search_id = call.data[3:]
    
    bot.answer_callback_query(call.id, "Generating text file...")
    
    txt_data, error = osint.get_formatted_txt(search_id)
    if error:
        bot.send_message(call.message.chat.id, f"❌ Error: {error}")
        return
        
    temp_dir = tempfile.gettempdir()
    filename = f"Search_Results_{search_id[:8]}.txt"
    filepath = os.path.join(temp_dir, filename)
    
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(txt_data)
            
        with open(filepath, 'rb') as f:
            bot.send_document(
                call.message.chat.id, 
                f, 
                caption="Here is the full search data.",
                reply_to_message_id=call.message.message_id
            )
    except Exception as e:
        bot.send_message(call.message.chat.id, f"❌ Error preparing document: {str(e)}")
    finally:
        if os.path.exists(filepath):
            os.remove(filepath)


@bot.message_handler(func=lambda message: True)
def handle_text(message):
    """Handle regular text messages as search queries"""
    is_private = message.chat.type == 'private'
    
    is_mentioned = False
    if BOT_USERNAME and message.text and f"@{BOT_USERNAME}" in message.text.lower():
        is_mentioned = True
        
    is_reply_to_bot = False
    if message.reply_to_message and BOT_USER and message.reply_to_message.from_user.id == BOT_USER.id:
        is_reply_to_bot = True
        
    if not is_private and not is_mentioned and not is_reply_to_bot:
        return
        
    user_id = str(message.from_user.id)
    check_user_registered(message)
    
    query = message.text.strip()
    
    if BOT_USERNAME and f"@{BOT_USERNAME}" in query.lower():
        query = re.sub(re.escape(f"@{BOT_USERNAME}"), "", query, flags=re.IGNORECASE).strip()
        
    if len(query) < 3:
        bot.reply_to(message, "Query must be at least 3 characters. Use /help for commands.")
        return
    
    osint_user_id = user_context[user_id]['osint_id']
    status_msg = bot.reply_to(message, "🔍 Searching...")
    
    try:
        result = osint.search(query, osint_user_id)
        
        if result.get("status") == "success":
            count = result.get("count", 0)
            
            if count == 0:
                bot.edit_message_text("❌ No records found.", message.chat.id, status_msg.message_id)
                return
            
            if "file" in result:
                output = f"✅ Found {count} record(s)\n\n"
                output += f"📁 Large dataset saved\n\n"
                output += "📋 Sample records:\n\n"
                
                sample = result.get("sample", [])[:3]
                for i, record in enumerate(sample, 1):
                    output += f"<b>Record {i}:</b>\n"
                    output += f"👤 Name: {record.get('name', 'N/A')}\n"
                    output += f"👨 Father: {record.get('fname', 'N/A')}\n"
                    output += f"📱 Mobile: {record.get('mobile', 'N/A')}\n"
                    output += f"📲 Alt: {record.get('alt', 'N/A')}\n"
                    output += f"🏠 Address: {record.get('address', 'N/A')}\n"
                    output += f"🏘️ Circle: {record.get('circle', 'N/A')}\n"
                    output += f"📧 Email: {record.get('email', 'N/A')}\n\n"
            else:
                output = f"✅ Found {count} record(s):\n\n"
                
                data = result.get("data", [])
                for i, record in enumerate(data, 1):
                    output += f"<b>Record {i}:</b>\n"
                    output += f"👤 Name: {record.get('name', 'N/A')}\n"
                    output += f"👨 Father: {record.get('fname', 'N/A')}\n"
                    output += f"📱 Mobile: {record.get('mobile', 'N/A')}\n"
                    output += f"📲 Alt: {record.get('alt', 'N/A')}\n"
                    output += f"🏠 Address: {record.get('address', 'N/A')}\n"
                    output += f"🏘️ Circle: {record.get('circle', 'N/A')}\n"
                    output += f"📧 Email: {record.get('email', 'N/A')}\n\n"
            
            send_search_results(message.chat.id, status_msg, result, output)
        else:
            bot.edit_message_text(f"❌ {result.get('message', 'Unknown error')}", message.chat.id, status_msg.message_id)
            
    except Exception as e:
        bot.edit_message_text(f"❌ Error: {str(e)}", message.chat.id, status_msg.message_id)


def start_health_check():
    """Start a lightweight HTTP server on the PORT env var for hosting health checks (e.g. Render)"""
    port_str = os.environ.get("PORT")
    if not port_str:
        return
        
    try:
        port = int(port_str)
    except ValueError:
        return

    class HealthHandler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-type", "text/plain")
            self.end_headers()
            self.wfile.write(b"OK")
            
        def log_message(self, format, *args):
            return

    def run_server():
        socketserver.TCPServer.allow_reuse_address = True
        try:
            with socketserver.TCPServer(("0.0.0.0", port), HealthHandler) as httpd:
                print(f"Health check server running on port {port}")
                httpd.serve_forever()
        except Exception as e:
            print(f"Error starting health check server: {e}")
            
    server_thread = threading.Thread(target=run_server)
    server_thread.daemon = True
    server_thread.start()


if __name__ == "__main__":
    print("🤖 OSINT Telegram Bot Started")
    start_health_check()
    print("Polling for messages...")
    while True:
        try:
            bot.infinity_polling(skip_pending=True, timeout=60, long_polling_timeout=60)
        except Exception as e:
            print(f"Polling error occurred: {e}")
            time.sleep(5)

