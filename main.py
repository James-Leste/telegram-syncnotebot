import logging
import os
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    MessageHandler,
    filters,
    ConversationHandler,
)
from github import Github, GithubException
from dotenv import load_dotenv

_ = load_dotenv()
# --- Configuration ---
# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)

# State definitions for ConversationHandler
WAITING_FOR_TITLE = 1
WAITING_FOR_CONTENT = 2

# In-memory user configuration storage (For MVP only. Use a DB for production)
# Structure: {user_id: {"token": str, "repo_url": str, "dir_path": str}}
user_configs = {}

# --- Helper Functions ---

def get_user_config(user_id):
    if user_id not in user_configs:
        user_configs[user_id] = {}
    return user_configs[user_id]

def is_configured(user_id):
    cfg = user_configs.get(user_id, {})
    return all(k in cfg for k in ["token", "repo_url", "dir_path"])

def sanitize_filename(title):
    """Sanitizes the title to be safe for filenames."""
    return "".join([c for c in title if c.isalpha() or c.isdigit() or c in (' ', '-', '_')]).rstrip()

async def push_to_github(user_id, title, content):
    cfg = user_configs[user_id]
    token = cfg['token']
    repo_name = cfg['repo_url'].replace("https://github.com/", "").replace(".git", "")
    directory = cfg['dir_path'].strip("/")
    
    filename = f"{sanitize_filename(title).replace(' ', '_')}.md"
    file_path = f"{directory}/{filename}" if directory else filename

    try:
        g = Github(token)
        repo = g.get_repo(repo_name)
        
        try:
            # Check if file exists to update it
            contents = repo.get_contents(file_path)
            repo.update_file(contents.path, f"Update note: {title}", content, contents.sha)
            return f"Updated existing note at `{file_path}`"
        except Exception:
            # Create new file
            repo.create_file(file_path, f"Create note: {title}", content)
            return f"Created new note at `{file_path}`"
            
    except GithubException as e:
        logging.error(f"Github Error: {e}")
        return f"Failed to push to GitHub. Error: {e.data.get('message', 'Unknown error')}"
    except Exception as e:
        logging.error(f"General Error: {e}")
        return f"An error occurred: {str(e)}"

# --- Command Handlers ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "📝 **Idea Tracker Bot**\n\n"
        "**Configuration:**\n"
        "/token <token> - Set your GitHub Personal Access Token\n"
        "/url <url> - Set GitHub Repository URL (e.g., user/repo)\n"
        "/dir <path> - Set directory path inside repo (e.g., notes/ideas)\n\n"
        "**Usage:**\n"
        "/note [optional title] - Create a new note\n"
    )
    await update.message.reply_text(help_text, parse_mode='Markdown')

async def set_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /token <your_github_token>")
        return
    
    token = context.args[0]
    get_user_config(update.effective_user.id)['token'] = token
    await update.message.reply_text("✅ GitHub Token set successfully.")

async def set_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /url <user/repo>")
        return
    
    url = context.args[0]
    get_user_config(update.effective_user.id)['repo_url'] = url
    await update.message.reply_text(f"✅ Repository set to: {url}")

async def set_dir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /dir <path/to/folder>")
        return
    
    path = context.args[0]
    get_user_config(update.effective_user.id)['dir_path'] = path
    await update.message.reply_text(f"✅ Directory path set to: {path}")

# --- Conversation Handler for /note ---

async def note_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_configured(update.effective_user.id):
        await update.message.reply_text("⚠️ You are missing configuration details.")
        await start(update, context)
        return ConversationHandler.END

    # Check if title was provided in command arguments
    if context.args:
        title = " ".join(context.args)
        context.user_data['note_title'] = title
        await update.message.reply_text(f"Title: **{title}**\n\nPlease enter the content for your note:", parse_mode='Markdown')
        return WAITING_FOR_CONTENT
    else:
        await update.message.reply_text("Please enter a **Title** for your note:", parse_mode='Markdown')
        return WAITING_FOR_TITLE

async def receive_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    title = update.message.text
    context.user_data['note_title'] = title
    await update.message.reply_text(f"Title set. Now enter the **Content**:", parse_mode='Markdown')
    return WAITING_FOR_CONTENT

async def receive_content(update: Update, context: ContextTypes.DEFAULT_TYPE):
    content = update.message.text
    title = context.user_data.get('note_title')
    user_id = update.effective_user.id
    
    await update.message.reply_text("⏳ Pushing to GitHub...")
    
    result = await push_to_github(user_id, title, content)
    
    await update.message.reply_text(result)
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Note taking cancelled.")
    return ConversationHandler.END

async def unknown(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)

# --- Main Execution ---

if __name__ == '__main__':
    # REPLACE THIS WITH YOUR TELEGRAM BOT TOKEN
    TELEGRAM_TOKEN = os.getenv("TOKEN", default="")
    
    application = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    # Note Conversation Handler
    note_handler = ConversationHandler(
        entry_points=[CommandHandler('note', note_start)],
        states={
            WAITING_FOR_TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_title)],
            WAITING_FOR_CONTENT: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_content)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    application.add_handler(CommandHandler('start', start))
    application.add_handler(CommandHandler('token', set_token))
    application.add_handler(CommandHandler('url', set_url))
    application.add_handler(CommandHandler('dir', set_dir))
    application.add_handler(note_handler)
    
    # Catch-all for unknown commands (Must be last)
    application.add_handler(MessageHandler(filters.COMMAND, unknown))

    print("Bot is running...")
    application.run_polling()
