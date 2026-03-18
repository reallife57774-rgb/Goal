import os
import re
import io
import asyncio
from pathlib import Path
from dotenv import load_dotenv
import telebot
from telebot import types
from pymongo import MongoClient
from bson import ObjectId
from PyPDF2 import PdfReader
import fitz
from gtts import gTTS
import logging
import tempfile
import time
from PIL import Image
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import sympy as sp
from sympy import symbols, lambdify, sympify, solve
from sympy.parsing.sympy_parser import parse_expr, standard_transformations, implicit_multiplication_application

# Use Google Generative AI instead of emergentintegrations
import google.generativeai as genai

# Load environment
load_dotenv()

# Configuration
BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN')
OWNER_ID = int(os.environ.get('OWNER_TELEGRAM_ID', 0))
OWNER_CONTACT = os.environ.get('OWNER_CONTACT', '@owner')
GEMINI_API_KEY = os.environ.get('EMERGENT_LLM_KEY')
MONGO_URL = os.environ.get('MONGO_URL')
DB_NAME = os.environ.get('DB_NAME', 'telegram_study_bot')

# Configure Gemini
genai.configure(api_key=GEMINI_API_KEY)

# Initialize bot with non-threaded polling
bot = telebot.TeleBot(BOT_TOKEN, threaded=False)

# MongoDB
mongo_client = MongoClient(MONGO_URL)
db = mongo_client[DB_NAME]

# Logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

SUBJECTS = ['Chemistry', 'Physics', 'Maths', 'Agriculture', 'English', 'IT', 'Biology']

# In-memory chat sessions
user_sessions = {}

def get_user(telegram_id):
    return db.users.find_one({"telegram_id": telegram_id})

def create_user(telegram_id, username, first_name):
    user = {
        "telegram_id": telegram_id,
        "username": username,
        "first_name": first_name,
        "status": "pending" if telegram_id != OWNER_ID else "approved",
        "language": "en",
        "voice_enabled": False
    }
    db.users.insert_one(user)
    return user

def detect_language(text):
    if re.search('[\u1200-\u137F]', text):
        return "am"
    return "en"

def remove_markdown_chars(text):
    for char in ['*', '_', '`', '~', '|', '$', '@', '#']:
        text = text.replace(char, '')
    return text

def get_or_create_chat_session(telegram_id):
    if telegram_id not in user_sessions:
        model = genai.GenerativeModel(
            'gemini-2.0-flash-exp',
            system_instruction="""You are a friendly 11th-grade teacher. Explain concepts clearly with step-by-step reasoning. 
            Be encouraging and patient. Support both English and Amharic."""
        )
        user_sessions[telegram_id] = model.start_chat(history=[])
    return user_sessions[telegram_id]

async def get_gemini_response(user_message, language, user_id):
    try:
        chat = get_or_create_chat_session(user_id)
        response = await asyncio.to_thread(chat.send_message, user_message)
        text = response.text
        
        if language == "am":
            text = remove_markdown_chars(text)
        
        if len(text) > 3500:
            text = text[:3500] + "\n\n(Ask me to continue for more)"
        
        return text
    except Exception as e:
        logger.error(f"Gemini error: {e}")
        return "Sorry, I had trouble processing that. Please try again."

def create_feature_keyboard():
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    keyboard.add(
        types.InlineKeyboardButton("💬 AI Chat", callback_data="feature_chat"),
        types.InlineKeyboardButton("📚 Subjects", callback_data="show_subjects")
    )
    keyboard.add(
        types.InlineKeyboardButton("📝 Homework", callback_data="feature_homework"),
        types.InlineKeyboardButton("📋 Assignment", callback_data="feature_assignment")
    )
    keyboard.add(
        types.InlineKeyboardButton("⚙️ Settings", callback_data="show_settings")
    )
    return keyboard

def create_subject_keyboard():
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    buttons = [types.InlineKeyboardButton(s, callback_data=f"subject_{s}") for s in SUBJECTS]
    keyboard.add(*buttons)
    return keyboard

def create_settings_keyboard(voice_enabled):
    keyboard = types.InlineKeyboardMarkup()
    voice_text = "🔊 Voice: ON" if voice_enabled else "🔇 Voice: OFF"
    keyboard.add(types.InlineKeyboardButton(voice_text, callback_data="toggle_voice"))
    keyboard.add(types.InlineKeyboardButton("🔙 Back", callback_data="back_to_menu"))
    return keyboard

@bot.message_handler(commands=['start'])
def handle_start(message):
    telegram_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name
    
    user = get_user(telegram_id)
    
    if not user:
        create_user(telegram_id, username, first_name)
        
        if telegram_id != OWNER_ID:
            # Notify owner
            try:
                keyboard = types.InlineKeyboardMarkup()
                keyboard.add(
                    types.InlineKeyboardButton("✅ Approve", callback_data=f"approve_{telegram_id}"),
                    types.InlineKeyboardButton("❌ Reject", callback_data=f"reject_{telegram_id}")
                )
                bot.send_message(
                    OWNER_ID,
                    f"🆕 New User\nName: {first_name}\nUsername: @{username or 'N/A'}\nID: {telegram_id}",
                    reply_markup=keyboard
                )
            except:
                pass
            
            bot.reply_to(message, f"⏳ Wait For bot king accept K.K✅\n\nContact: {OWNER_CONTACT}")
        else:
            bot.reply_to(message, "👑 Welcome Bot King!", reply_markup=create_feature_keyboard())
    else:
        if user['status'] == 'approved':
            bot.reply_to(
                message,
                f"🎓 Hey {first_name}! I'm your AI teacher! 👋\n\nAsk me anything or use the menu below!",
                reply_markup=create_feature_keyboard()
            )
        else:
            bot.reply_to(message, "⏳ Still pending approval.")

@bot.callback_query_handler(func=lambda call: call.data == 'feature_chat')
def handle_chat(call):
    bot.answer_callback_query(call.id, "💬 Chat activated!")
    bot.send_message(call.message.chat.id, "💬 AI Chat Mode!\n\nAsk me anything! I'll answer with reasoning.")

@bot.callback_query_handler(func=lambda call: call.data == 'show_subjects')
def handle_subjects(call):
    bot.edit_message_text(
        "📚 Select a subject:",
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=create_subject_keyboard()
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith('subject_'))
def handle_subject(call):
    subject = call.data.replace('subject_', '')
    db.users.update_one({"telegram_id": call.from_user.id}, {"$set": {"current_subject": subject}})
    bot.answer_callback_query(call.id, f"✅ {subject} selected")
    bot.send_message(call.message.chat.id, f"📚 {subject} selected! Ask me anything!")

@bot.callback_query_handler(func=lambda call: call.data == 'show_settings')
def handle_settings(call):
    user = get_user(call.from_user.id)
    voice = user.get('voice_enabled', False)
    bot.edit_message_text(
        f"⚙️ Settings\n\nVoice: {'ON' if voice else 'OFF'}",
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=create_settings_keyboard(voice)
    )

@bot.callback_query_handler(func=lambda call: call.data == 'toggle_voice')
def handle_toggle_voice(call):
    user = get_user(call.from_user.id)
    new_voice = not user.get('voice_enabled', False)
    db.users.update_one({"telegram_id": call.from_user.id}, {"$set": {"voice_enabled": new_voice}})
    bot.answer_callback_query(call.id, f"🔊 Voice {'ON' if new_voice else 'OFF'}")
    bot.edit_message_reply_markup(
        chat_id=call.message.chat.id,
        message_id=call.message.message_id,
        reply_markup=create_settings_keyboard(new_voice)
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith('approve_'))
def handle_approve(call):
    if call.from_user.id != OWNER_ID:
        return
    
    user_id = int(call.data.replace('approve_', ''))
    db.users.update_one({"telegram_id": user_id}, {"$set": {"status": "approved"}})
    bot.answer_callback_query(call.id, "✅ Approved")
    bot.edit_message_text(f"{call.message.text}\n\n✅ APPROVED", chat_id=call.message.chat.id, message_id=call.message.message_id)
    
    try:
        bot.send_message(user_id, "🎉 You're approved! Type /start to begin.")
    except:
        pass

@bot.callback_query_handler(func=lambda call: call.data.startswith('reject_'))
def handle_reject(call):
    if call.from_user.id != OWNER_ID:
        return
    
    user_id = int(call.data.replace('reject_', ''))
    db.users.update_one({"telegram_id": user_id}, {"$set": {"status": "rejected"}})
    bot.answer_callback_query(call.id, "❌ Rejected")
    bot.edit_message_text(f"{call.message.text}\n\n❌ REJECTED", chat_id=call.message.chat.id, message_id=call.message.message_id)

@bot.message_handler(func=lambda message: True)
def handle_message(message):
    user = get_user(message.from_user.id)
    
    if not user or user['status'] != 'approved':
        bot.reply_to(message, "❌ Not approved. Type /start")
        return
    
    text = message.text
    language = detect_language(text)
    
    bot.send_chat_action(message.chat.id, 'typing')
    
    async def get_response():
        return await get_gemini_response(text, language, message.from_user.id)
    
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    response = loop.run_until_complete(get_response())
    loop.close()
    
    bot.reply_to(message, response)

if __name__ == "__main__":
    logger.info("🤖 Bot starting...")
    logger.info(f"Owner ID: {OWNER_ID}")
    
    # Use non-threaded polling to avoid conflicts
    while True:
        try:
            logger.info("✅ Bot polling...")
            bot.polling(none_stop=True, interval=3, timeout=60)
        except Exception as e:
            logger.error(f"⚠️ Error: {e}")
            logger.info("🔄 Restarting in 5 seconds...")
            time.sleep(5)