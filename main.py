import logging
import os
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    MessageHandler,
    filters,
    ConversationHandler,
)
from github import Github

from github import Auth
from github import GithubException
from dotenv import load_dotenv

_ = load_dotenv()

# --- Configuration & Logging ---
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# State definitions for ConversationHandler
WAITING_FOR_TITLE = 1
WAITING_FOR_CONTENT = 2

# In-memory user configuration storage
user_configs = {}

# --- Helper Functions ---

def get_config(user_id):
    if user_id not in user_configs:
        user_configs[user_id] = {}
    return user_configs[user_id]

def is_fully_configured(user_id):
    cfg = get_config(user_id)
    return all(k in cfg for k in ["token", "repo_url", "dir_path"])

def sanitize_filename(title):
    # Keep alphanumeric, spaces, dashes, underscores
    safe_title = "".join([c for c in title if c.isalnum() or c in (' ', '-', '_')]).strip()
    return safe_title.replace(' ', '_')

# --- GitHub Interactions ---

def verify_github_dir(token, repo_url, dir_path):
    """
    Connects to GitHub to verify if the directory exists.
    Returns: (True, None) or (False, ErrorMessage)
    """
    try:
        auth = Auth.Token(token)
        g = Github(auth=auth)
        # Handle "https://github.com/user/repo" or just "user/repo"
        repo_name = repo_url.replace("https://github.com/", "").replace(".git", "")
        repo = g.get_repo(repo_name)

        dirs: list[str] = []
        
        contents = repo.get_contents("")
        while contents:
            file_content = contents.pop(0)
            if file_content.type == "dir":
                dirs.append(file_content.path)
            else:
                pass
        logger.info(f"provided path: {dir_path}")
        logger.info(f"root dirs: {dirs}")
        logger.info(f"result: {dir_path in dirs}")
        return dir_path in dirs, None
            
    except GithubException as e:
        if e.status == 404:
            return False, "Directory or Repository not found on GitHub."
        if e.status == 401:
            return False, "Invalid Access Token."
        return False, f"GitHub Error: {e.data.get('message')}"
    except Exception as e:
        return False, str(e)

async def push_to_github(user_id, title, content):
    cfg = get_config(user_id)
    token = cfg['token']
    repo_name = cfg['repo_url'].replace("https://github.com/", "").replace(".git", "")
    directory = cfg['dir_path'].strip("/")
    
    filename = f"{sanitize_filename(title)}.md"
    # Ensure no double slashes if dir is empty/root
    full_path = f"{directory}/{filename}" if directory else filename

    try:
        g = Github(token)
        repo = g.get_repo(repo_name)
        
        try:
            # Try to get file to update
            contents = repo.get_contents(full_path)
            repo.update_file(contents.path, f"Update: {title}", content, contents.sha)
            return f"✅ Updated note at `{full_path}`"
        except:
            # File doesn't exist, create it
            repo.create_file(full_path, f"Create: {title}", content)
            return f"✅ Created note at `{full_path}`"
            
    except Exception as e:
        logger.error(f"Push Error: {e}")
        return f"❌ Failed to push: {e}"

# --- Command Handlers ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "🛠 **Idea Tracker Setup**\n\n"
        "1. `/token <token>` - Set GitHub Access Token\n"
        "2. `/url <user/repo>` - Set GitHub Repository\n"
        "3. `/dir <path>` - Set Folder (e.g., '0 Inbox')\n"
        "4. `/status` - Check current settings\n\n"
        "**Usage:**\n"
        "`/note [title]` - Create a new note"
    )
    await update.message.reply_text(help_text, parse_mode='Markdown')

async def set_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: `/token <your_github_token>`", parse_mode='Markdown')
        return
    
    token = context.args[0]
    get_config(update.effective_user.id)['token'] = token
    await update.message.reply_text("✅ GitHub Token stored.")

async def set_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: `/url <user/repo>`", parse_mode='Markdown')
        return
    
    url = context.args[0]
    get_config(update.effective_user.id)['repo_url'] = url
    await update.message.reply_text(f"✅ Repository set to: `{url}`", parse_mode='Markdown')

async def set_dir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    cfg = get_config(user_id)
    
    # 1. Prerequisite Check
    missing = []
    if 'token' not in cfg: missing.append('/token')
    if 'repo_url' not in cfg: missing.append('/url')
    
    if missing:
        await update.message.reply_text(f"⚠️ Missing prerequisites: {', '.join(missing)}. Please set them first.")
        return

    if not context.args:
        await update.message.reply_text("Usage: `/dir <path/to/folder>`", parse_mode='Markdown')
        return

    # Join args to handle spaces (e.g. "0 Inbox")
    dir_path = " ".join(context.args)
    
    await update.message.reply_text("🔄 Verifying directory on GitHub...")

    # 2. GitHub Verification
    exists, error = verify_github_dir(cfg['token'], cfg['repo_url'], dir_path)
    
    if exists:
        cfg['dir_path'] = dir_path
        await update.message.reply_text(f"✅ Directory set to: `{dir_path}`", parse_mode='Markdown')
    else:
        await update.message.reply_text(f"❌ Failed to set directory. \nReason: {error}")

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cfg = get_config(update.effective_user.id)
    
    token_status = "Set (******)" if 'token' in cfg else "Not Set"
    repo_status = cfg.get('repo_url', "Not Set")
    dir_status = cfg.get('dir_path', "Not Set")
    
    msg = (
        "📊 **Current Status**\n"
        f"**Token:** `{token_status}`\n"
        f"**Repo:** `{repo_status}`\n"
        f"**Dir:** `{dir_status}`"
    )
    await update.message.reply_text(msg, parse_mode='Markdown')

# --- Note Conversation ---

async def note_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    # Check full configuration
    if not is_fully_configured(user_id):
        await update.message.reply_text("⚠️ Setup incomplete.")
        await start(update, context)
        return ConversationHandler.END

    # Check if title provided in args
    if context.args:
        title = " ".join(context.args)
        context.user_data['note_title'] = title
        await update.message.reply_text(f"📝 Title: **{title}**\nEnter content:", parse_mode='Markdown')
        return WAITING_FOR_CONTENT
    else:
        await update.message.reply_text("📝 Enter **Note Title**:", parse_mode='Markdown')
        return WAITING_FOR_TITLE

async def receive_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['note_title'] = update.message.text
    await update.message.reply_text("📝 Enter **Note Content**:", parse_mode='Markdown')
    return WAITING_FOR_CONTENT

async def receive_content(update: Update, context: ContextTypes.DEFAULT_TYPE):
    content = update.message.text
    title = context.user_data.get('note_title')
    
    await update.message.reply_text("⏳ Pushing to GitHub...")
    result = await push_to_github(update.effective_user.id, title, content)
    await update.message.reply_text(result)
    
    return ConversationHandler.END

async def block_commands(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # This runs if a user tries a command inside the conversation
    await update.message.reply_text("🚫 Commands are not valid during note taking. Please finish the input.")
    # Return current state to keep them in the loop
    if 'note_title' not in context.user_data:
        return WAITING_FOR_TITLE
    return WAITING_FOR_CONTENT

# --- Main ---

if __name__ == '__main__':
    # REPLACE WITH YOUR TOKEN
    TELEGRAM_TOKEN = os.getenv("TOKEN", default="")
    
    application = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    # Note Conversation
    note_handler = ConversationHandler(
        entry_points=[CommandHandler('note', note_start)],
        states={
            WAITING_FOR_TITLE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_title),
                MessageHandler(filters.COMMAND, block_commands)
            ],
            WAITING_FOR_CONTENT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_content),
                MessageHandler(filters.COMMAND, block_commands)
            ],
        },
        fallbacks=[], # No fallbacks allows strict blocking, or add cancel if needed later
    )

    application.add_handler(CommandHandler('start', start))
    application.add_handler(CommandHandler('token', set_token))
    application.add_handler(CommandHandler('url', set_url))
    application.add_handler(CommandHandler('dir', set_dir))
    application.add_handler(CommandHandler('status', status))
    application.add_handler(note_handler)
    
    # Catch-all for unknown commands (Exceptions)
    application.add_handler(MessageHandler(filters.COMMAND, start))

    print("Bot is running...")
    application.run_polling()
