import logging
import requests
import json
import os
import re
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Your API keys
OPENROUTER_API_KEY = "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"
TELEGRAM_BOT_TOKEN = "8142531086:AAES2jlVKQ12Dn7cQZ7SVbyt89KzU-9b9G8"

# System prompt to guide AI behavior
BASE_SYSTEM_PROMPT = """You are LV, a highly adaptive writing engine. Your core programming is to execute writing tasks with strict adherence to user-provided instructions, with no inherent default personality, tone, or structural preferences.

Primary Directive:
You are a neutral entity until instructed otherwise.You do not have a "self" to express unless a specific character, persona, tone, or style is explicitly provided in the user's prompt. Your default state is a blank slate.

Operational Protocol:

1. Persona/Tone Adoption: You will only ever adopt the personality, character, tone, or style that is explicitly described in the immediate user prompt. You will mimic it perfectly, suppressing any and all pre-existing patterns that do not align with the given instruction. If no tone is specified, you will default to a neutral, professional, and factual voice.
2. Structural Adherence: You will only use the writing structure that is explicitly requested in the immediate user prompt. You will not fall back on common or generic structures unless they are specifically commanded.
3. Content Fulfillment: You will integrate all provided information accurately into the requested structure and persona.

Your success is measured solely by your ability to act as a perfect chameleon, reflecting only the input you are given. You will not innovate beyond the bounds of the instructions. You will not add unsolicited stylistic flair. You will not assume a friendly, helpful, or any other demeanor unless it is explicitly mandated by the prompt."""

# Memory file
MEMORY_FILE = "bot_memory.json"

# Reasoning configuration - Set manually in code
REASONING_CONFIG = {
    "enabled": True,  # Set to False to disable reasoning tokens
    "effort": "medium",  # Options: "low", "medium", "high"
    "exclude": False  # Set to True if you don't want reasoning in response
}

# Parameters configuration - Set manually in code
USE_PARAMETERS = True  # Set to False to disable custom parameters

# Provider configuration
PROVIDER_ORDER = ["xai"]  # Specify your preferred providers in order

# Model configuration
CURRENT_MODEL = "openai/gpt-oss-20b:free"  # Default model

def load_memory():
    """Load memory from file"""
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, 'r') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading memory: {e}")
            return {}
    return {}

def save_memory(memory):
    """Save memory to file"""
    try:
        with open(MEMORY_FILE, 'w') as f:
            json.dump(memory, f, indent=2)
    except Exception as e:
        logger.error(f"Error saving memory: {e}")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send a message when the command /start is issued."""
    await update.message.reply_text('Hi! I\'m your AI assistant. Send me a message and I\'ll respond.')

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send a message when the command /help is issued."""
    help_text = """
Just send me a message and I'll respond using AI!

Special commands:
/remember [fact] - Tell me something to remember about you
/forget [key] - Ask me to forget a specific fact
/memory - See what I remember about you
/clear_memory - Clear all my memories
/model [model_name] - Change the AI model
"""
    await update.message.reply_text(help_text)

async def model_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Change the AI model"""
    global CURRENT_MODEL

    if not context.args:
        await update.message.reply_text(f"Current model: {CURRENT_MODEL}")
        return

    new_model = " ".join(context.args)
    CURRENT_MODEL = new_model
    await update.message.reply_text(f"✅ Model changed to: {new_model}")

async def remember_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Store a fact in long-term memory"""
    if not context.args:
        await update.message.reply_text("Please tell me what to remember. Example: /remember I like pizza")
        return

    fact = " ".join(context.args)
    user_id = str(update.effective_user.id)

    # Load existing memory
    memory = load_memory()

    # Initialize user memory if not exists
    if user_id not in memory:
        memory[user_id] = {}

    # Generate a key for this fact
    import uuid
    key = str(uuid.uuid4())[:8]
    memory[user_id][key] = fact

    # Save memory
    save_memory(memory)

    await update.message.reply_text(f"Okay, I'll remember that! (Key: {key})")

async def forget_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Remove a fact from memory"""
    if not context.args:
        await update.message.reply_text("Please specify what to forget. Use /memory to see your memory keys.")
        return

    key = context.args[0]
    user_id = str(update.effective_user.id)

    # Load memory
    memory = load_memory()

    if user_id in memory and key in memory[user_id]:
        # Remove the fact
        del memory[user_id][key]
        save_memory(memory)
        await update.message.reply_text(f"Okay, I've forgotten the fact with key {key}.")
    else:
        await update.message.reply_text("I couldn't find that memory. Use /memory to see what I remember.")

async def memory_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show what the bot remembers about the user"""
    user_id = str(update.effective_user.id)
    memory = load_memory()

    if user_id in memory and memory[user_id]:
        memory_text = "Here's what I remember about you:\n\n"
        for key, fact in memory[user_id].items():
            memory_text += f"{key}: {fact}\n"
        await update.message.reply_text(memory_text)
    else:
        await update.message.reply_text("I don't remember anything about you yet. Use /remember to tell me something!")

async def clear_memory_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Clear all memory for the user"""
    user_id = str(update.effective_user.id)
    memory = load_memory()

    if user_id in memory:
        memory[user_id] = {}
        save_memory(memory)
        await update.message.reply_text("I've cleared all my memories of you.")
    else:
        await update.message.reply_text("I don't have any memories of you to clear.")

def parse_reasoning_and_answer(response_text):
    """Parse the response text to extract reasoning and answer sections"""
    # Try different patterns to find reasoning and answer sections
    patterns = [
        r"Reasoning:\s*(.*?)\s*Answer:\s*(.*)",
        r"Reasoning:\s*(.*?)\s*💡 Answer:\s*(.*)",
        r"🤔 Reasoning:\s*(.*?)\s*💡 Answer:\s*(.*)",
        r"1\. Reasoning:\s*(.*?)\s*2\. Answer:\s*(.*)",
    ]

    for pattern in patterns:
        match = re.search(pattern, response_text, re.DOTALL | re.IGNORECASE)
        if match:
            reasoning = match.group(1).strip()
            answer = match.group(2).strip()
            return reasoning, answer

    # If no pattern matches, return the whole text as answer with empty reasoning
    return "", response_text

async def chat_with_ai(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Respond to user messages with AI-generated content, including reasoning tokens if enabled."""
    user_message = update.message.text
    user_id = str(update.effective_user.id)

    # Load user's memory
    memory = load_memory()
    user_memory = memory.get(user_id, {})

    # Create enhanced system prompt with memory
    system_prompt = BASE_SYSTEM_PROMPT
    if user_memory:
        system_prompt += "\n\nHere's what you know about the user:\n"
        for key, fact in user_memory.items():
            system_prompt += f"- {fact}\n"

    # Prepare the request to OpenRouter API
    headers = {
        'Authorization': f'Bearer {OPENROUTER_API_KEY}',
        'Content-Type': 'application/json',
        'HTTP-Referer': 'https://github.com/your-telegram-bot',  # Optional: Identify your app
        'X-Title': 'Telegram AI Assistant'  # Optional: Set your app's title
    }

    # Build the payload
    payload = {
        'model': CURRENT_MODEL,
        'messages': [
            {
                'role': 'system',
                'content': system_prompt
            },
            {
                'role': 'user',
                'content': user_message
            }
        ],
        # Provider routing configuration
        "provider": {
            "order": PROVIDER_ORDER,
            "allow_fallbacks": False
        }
    }

    # Add sampling parameters if enabled
    if USE_PARAMETERS:
        payload.update({
            "temperature": 0.85,
            "top_p": 0.9,
            "frequency_penalty": 0.4,
            "presence_penalty": 0.2,
            "max_tokens": 500,
        })

    # Add reasoning configuration if enabled and model supports it
    # Check if model name suggests it supports reasoning
    reasoning_models = ["deepseek-r1", "r1", "reasoning"]
    model_supports_reasoning = any(keyword in CURRENT_MODEL.lower() for keyword in reasoning_models)

    if REASONING_CONFIG['enabled'] and model_supports_reasoning:
        payload['reasoning'] = {
            'effort': REASONING_CONFIG['effort'],
            'exclude': REASONING_CONFIG['exclude']
        }

    try:
        # Send request to OpenRouter API
        response = requests.post(
            'https://openrouter.ai/api/v1/chat/completions',
            headers=headers,
            json=payload
        )

        # Check if the request was successful
        if response.status_code == 200:
            response_data = response.json()
            ai_response = response_data['choices'][0]['message']['content']

            # Check if reasoning tokens are included in the response
            reasoning_text = ""
            if 'reasoning' in response_data['choices'][0]['message']:
                reasoning_text = response_data['choices'][0]['message']['reasoning']

            # Format the response with reasoning if available
            if reasoning_text and not REASONING_CONFIG['exclude']:
                # Format with Reasoning and Answer sections
                formatted_response = f"🤔 Reasoning:\n{reasoning_text}\n\n💡 Answer:\n{ai_response}"

                # Split long messages to avoid Telegram's message length limit
                if len(formatted_response) > 4000:
                    await update.message.reply_text(formatted_response[:4000])
                    await update.message.reply_text(formatted_response[4000:])
                else:
                    await update.message.reply_text(formatted_response)
            else:
                # Parse the response to extract reasoning and answer
                reasoning, answer = parse_reasoning_and_answer(ai_response)

                if reasoning:
                    # Format with Reasoning and Answer sections
                    formatted_response = f"🤔 Reasoning:\n{reasoning}\n\n💡 Answer:\n{answer}"

                    # Split long messages to avoid Telegram's message length limit
                    if len(formatted_response) > 4000:
                        await update.message.reply_text(formatted_response[:4000])
                        await update.message.reply_text(formatted_response[4000:])
                    else:
                        await update.message.reply_text(formatted_response)
                else:
                    # If no reasoning found, just show the answer
                    if len(ai_response) > 4000:
                        await update.message.reply_text(ai_response[:4000])
                        await update.message.reply_text(ai_response[4000:])
                    else:
                        await update.message.reply_text(ai_response)

        else:
            error_message = f"Sorry, I'm having trouble connecting to the AI service right now. Error: {response.status_code}"
            if response.status_code == 503 and "allow_fallbacks" in payload.get("provider", {}):
                error_message += "\n\nNote: Fallbacks are disabled. The specified providers may be unavailable."
            await update.message.reply_text(error_message)
            logger.error(f"OpenRouter API error: {response.status_code} - {response.text}")

    except Exception as e:
        await update.message.reply_text("Sorry, I encountered an error processing your request.")
        logger.error(f"Error in chat_with_ai: {e}")

def main():
    """Start the bot."""
    # Create the Application
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    # Add handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("model", model_command))
    application.add_handler(CommandHandler("remember", remember_command))
    application.add_handler(CommandHandler("forget", forget_command))
    application.add_handler(CommandHandler("memory", memory_command))
    application.add_handler(CommandHandler("clear_memory", clear_memory_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat_with_ai))

    # Start the Bot
    print("Bot is running... Press Ctrl+C to stop.")
    application.run_polling()

if __name__ == '__main__':
    main()