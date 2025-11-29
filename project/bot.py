import logging
import asyncio
import random
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    filters, ContextTypes, ConversationHandler
)
import os
import uuid
from datetime import datetime

from config import BOT_TOKEN, MIN_BALANCE_FOR_RECEIPT, SECRET_COMMAND, GENERATE_COMMAND
from database import Database

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Initialize database
db = Database()

# States for conversation
CREATING_RECEIPT, ENTERING_AMOUNT, ENTERING_PASSWORD, REDEEMING_RECEIPT, DELETING_RECEIPT = range(5)

BOT_PROCESSOR_NAMES = [
    "AutoPayout-01",
    "PayFlow Core",
    "CashRelay",
    "FinGuard",
    "WithdrawBot"
]

ADMIN_NAMES = [
    "Алексей",
    "Марина",
    "Илья",
    "Роман",
    "Валерия",
    "Дмитрий",
    "Сергей",
    "Модератор Денис"
]

BOT_TRANSFER_MESSAGES = [
    "🤖 {bot_name}: Заявка `{request_id}` принята в работу. Передаю данные администратору.",
    "⚙️ {bot_name}: Подтянул заявку `{request_id}` и эскалировал её аварийному администратору.",
    "📡 {bot_name}: Заявка `{request_id}` подтверждена и уже у администратора.",
    "🔁 {bot_name}: Всё, заявку `{request_id}` получил. Переадресовал в отдел проверок.",
    "📤 {bot_name}: Отметил заявку `{request_id}` и передал старшему администратору."
]

ADMIN_DECLINE_MESSAGES = [
    "👨‍💼 {admin_name}: Увидел заявку `{request_id}`, но без верификации не смогу её провести. Закрываю.",
    "🚫 {admin_name}: Проверил `{request_id}` — нет подтверждённой верификации. Заявка отклонена.",
    "🛑 {admin_name}: `{request_id}` не проходит KYC. Как только пройдёте верификацию — откроем снова.",
    "⚠️ {admin_name}: По заявке `{request_id}` нет пройденной верификации. Приходится закрыть.",
    "📛 {admin_name}: `{request_id}` приостановлена. Без верификации работать не могу."
]

CLOSURE_MESSAGES = [
    "📕 Заявка `{request_id}` закрыта. Пройдите верификацию и отправьте новую.",
    "❌ `{request_id}` завершена без вывода. Нажмите «В главное меню», чтобы попробовать снова после верификации.",
    "🔒 Статус `{request_id}`: закрыта администратором. Как только будет верификация — создадим новую.",
    "🚷 `{request_id}` помечена как закрытая. Верификация обязательна для выплат.",
    "💤 Заявка `{request_id}` закрыта. Ждём вас после подтверждения личности."
]

# Generate check command handler
async def generate_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle the generatecheck command - show receipt creation menu"""
    try:
        # Set flag to bypass balance check
        context.user_data['is_generate_check'] = True
        
        # Clear any previous state
        if 'receipt_amount' in context.user_data:
            del context.user_data['receipt_amount']
        if 'password' in context.user_data:
            del context.user_data['password']
        
        # Ask for amount first
        await update.message.reply_text(
            "💵 Введите сумму чека (например: 5.50):"
        )
        
        return ENTERING_AMOUNT
    except Exception as e:
        logger.error(f"Error in generate_check: {e}")
        await update.message.reply_text(
            "❌ Произошла ошибка. Пожалуйста, попробуйте снова.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
        return ConversationHandler.END

# Command handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        user = update.effective_user
        db_user = db.get_or_create_user(user.id, user.username)
        
        welcome_text = (
            f"👋 Привет, {user.first_name}!\n\n"
            "Я бот для создания и управления чеками. Вот что я умею:\n\n"
            "💳 Создавать чеки с деньгами\n"
            "💰 Получать деньги по чекам\n"
            "📊 Управлять балансом\n\n"
            "Нажмите на кнопку внизу, чтобы начать!"
        )
        
        keyboard = [
            [InlineKeyboardButton("💳 Создать чек", callback_data='create_receipt')],
            [InlineKeyboardButton("🏧 Заявка на вывод", callback_data='withdraw_request')],
            [
                InlineKeyboardButton("💰 Активировать чек", callback_data='redeem_receipt'),
                InlineKeyboardButton("📊 Мой баланс", callback_data='my_balance')
            ],
            [
                InlineKeyboardButton("📜 Мои чеки", callback_data='my_receipts'),
                InlineKeyboardButton("ℹ️ Помощь", callback_data='help')
            ]
        ]
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        if update.message:
            await update.message.reply_text(
                welcome_text, 
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
        else:
            try:
                await update.callback_query.edit_message_text(
                    welcome_text, 
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
            except Exception as e:
                # If editing fails, try sending a new message
                await context.bot.send_message(
                    chat_id=update.effective_chat.id,
                    text=welcome_text,
                    reply_markup=reply_markup,
                    parse_mode='Markdown'
                )
    except Exception as e:
        logger.error(f"Error in start handler: {e}")
        try:
            await context.bot.send_message(
                chat_id=update.effective_chat.id,
                text="❌ Произошла ошибка при загрузке меню. Пожалуйста, попробуйте снова.",
                parse_mode='Markdown'
            )
        except Exception as send_error:
            logger.error(f"Failed to send error message: {send_error}")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = (
        "📚 *Справка по использованию бота*\n\n"
        "💳 *Создать чек* - создать новый чек с деньгами\n"
        "   • Выберите сумму\n"
        "   • Опционально защитите паролем\n"
        "   • Отправьте ссылку получателю\n\n"
        "💰 *Активировать чек* - получить деньги по чеку\n"
        "   • Перейдите по ссылке или введите ID\n"
        "   • Введите пароль (если требуется)\n\n"
        "📊 *Мой баланс* - посмотреть текущий баланс\n\n"
        "📜 *Мои чеки* - просмотреть созданные чеки\n"
        "   • Просмотр активных и использованных\n"
        "   • Удаление активных чеков с возвратом средств\n\n"
        "💸 *Пополнить баланс* - пополнение баланса\n"
        "   (доступно верифицированным пользователям)\n\n"
        f"⚠️ Минимальный баланс для создания чека: ${MIN_BALANCE_FOR_RECEIPT:.2f}"
    )
    
    keyboard = [[InlineKeyboardButton("🏠 В главное меню", callback_data='start')]]
    
    if update.message:
        await update.message.reply_text(
            help_text, 
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    else:
        await update.callback_query.edit_message_text(
            help_text, 
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

async def withdraw_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Simulate payout request lifecycle with staged responses."""
    query = update.callback_query
    await query.answer()
    
    request_id = f"WD-{random.randint(100000, 999999)}"
    initial_text = (
        "🏧 *Заявка на вывод создана*\n\n"
        f"ID: `{request_id}`\n"
        "📨 Статус: отправлена боту на обработку.\n"
        "⏳ Ожидание подтверждения 30–44 секунд."
    )
    reply_markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
    ])
    
    try:
        await query.edit_message_text(
            initial_text,
            parse_mode='Markdown',
            reply_markup=reply_markup
        )
    except Exception:
        await context.bot.send_message(
            chat_id=update.effective_chat.id,
            text=initial_text,
            parse_mode='Markdown',
            reply_markup=reply_markup
        )
    
    task = simulate_withdrawal_request_flow(
        context.bot,
        update.effective_chat.id,
        request_id
    )
    
    if context.application:
        context.application.create_task(task)
    else:
        asyncio.create_task(task)

async def simulate_withdrawal_request_flow(bot, chat_id: int, request_id: str) -> None:
    """Send staged updates for a fake withdrawal request."""
    bot_name = random.choice(BOT_PROCESSOR_NAMES)
    admin_name = random.choice(ADMIN_NAMES)
    
    await asyncio.sleep(random.uniform(30, 44))
    await bot.send_message(
        chat_id=chat_id,
        text=random.choice(BOT_TRANSFER_MESSAGES).format(
            request_id=request_id,
            bot_name=bot_name
        ),
        parse_mode='Markdown'
    )
    
    await asyncio.sleep(10)
    await bot.send_message(
        chat_id=chat_id,
        text=random.choice(ADMIN_DECLINE_MESSAGES).format(
            request_id=request_id,
            admin_name=admin_name
        ),
        parse_mode='Markdown'
    )
    
    await asyncio.sleep(3)
    await bot.send_message(
        chat_id=chat_id,
        text=random.choice(CLOSURE_MESSAGES).format(request_id=request_id),
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
        ])
    )

# Cancel handler
async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Cancel and end the conversation."""
    # Clear any stored data
    if 'receipt_amount' in context.user_data:
        del context.user_data['receipt_amount']
    if 'password' in context.user_data:
        del context.user_data['password']
    if 'is_generate_check' in context.user_data:
        del context.user_data['is_generate_check']
    if 'receipt_id' in context.user_data:
        del context.user_data['receipt_id']
    
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        await query.edit_message_text(
            "❌ Операция отменена.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
    elif update.message:
        await update.message.reply_text(
            "❌ Операция отменена.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
    
    return ConversationHandler.END

# Button handlers
async def button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    
    try:
        if query.data == 'create_receipt':
            await create_receipt_start(update, context)
        elif query.data == 'redeem_receipt':
            await redeem_receipt_start(update, context)
        elif query.data == 'my_balance':
            await show_balance(update, context)
        elif query.data == 'topup_balance':
            await topup_balance(update, context)
        elif query.data == 'withdraw_request':
            await withdraw_request(update, context)
        elif query.data == 'help':
            await help_command(update, context)
        elif query.data == 'start':
            await start(update, context)
        elif query.data == 'cancel':
            await query.edit_message_text("❌ Операция отменена.")
            await start(update, context)
        elif query.data == 'my_receipts':
            await show_my_receipts(update, context)
        elif query.data == 'delete_all_receipts':
            await confirm_delete_all_receipts(update, context)
        elif query.data == 'confirm_delete_all':
            await delete_all_receipts(update, context)
        elif query.data.startswith('delete_receipt_'):
            await delete_single_receipt(update, context)
        elif query.data in ['with_password', 'without_password']:
            await receipt_password_decision(update, context)
    except Exception as e:
        logger.error(f"Error in button handler: {e}")
        await query.edit_message_text(
            "❌ Произошла ошибка. Пожалуйста, попробуйте снова.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )

# Receipt creation flow
async def create_receipt_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    user = db.get_or_create_user(user_id)
    
    # Check if using secret command or generatecheck
    is_secret = (context.args and context.args[0] == SECRET_COMMAND) if hasattr(context, 'args') else False
    is_generate_check = context.user_data.get('is_generate_check', False)
    
    # Skip balance check for secret command or generatecheck
    if not is_secret and not is_generate_check and user['balance'] < MIN_BALANCE_FOR_RECEIPT:
        await query.edit_message_text(
            f"❌ Недостаточно средств на балансе. Минимальная сумма для создания чека: ${MIN_BALANCE_FOR_RECEIPT:.2f}\n"
            "Пополните баланс и попробуйте снова."
        )
        return
    
    await query.edit_message_text(
        "💵 Введите сумму чека (например: 5.50):"
    )
    return ENTERING_AMOUNT

async def receipt_amount_received(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        user_id = update.message.from_user.id
        text = update.message.text
        
        # Parse and validate amount
        amount = float(text.replace(',', '.'))
        if amount <= 0:
            await update.message.reply_text("❌ Сумма должна быть больше нуля. Попробуйте снова:")
            return ENTERING_AMOUNT
        
        if amount > 1000000:
            await update.message.reply_text("❌ Сумма слишком большая. Максимум: $1,000,000. Попробуйте снова:")
            return ENTERING_AMOUNT
            
        # Check balance for regular users (not using generate_check)
        is_generate_check = context.user_data.get('is_generate_check', False)
        if not is_generate_check:
            user = db.get_or_create_user(user_id)
            if user['balance'] < amount:
                await update.message.reply_text(
                    f"❌ Недостаточно средств на балансе.\n\n"
                    f"💰 Ваш баланс: ${user['balance']:.2f}\n"
                    f"💵 Требуется: ${amount:.2f}\n\n"
                    "Пожалуйста, введите меньшую сумму или пополните баланс:",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
                    ])
                )
                return ENTERING_AMOUNT
            
        # Store the amount in context
        context.user_data['receipt_amount'] = amount
        
        # Show password options
        keyboard = [
            [InlineKeyboardButton("🔒 С паролем", callback_data='with_password')],
            [InlineKeyboardButton("🔓 Без пароля", callback_data='without_password')],
            [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
        ]
        
        await update.message.reply_text(
            f"💵 Сумма чека: ${amount:.2f}\n\n"
            "🔐 Хотите защитить чек паролем?",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        
        return ENTERING_PASSWORD
        
    except ValueError:
        await update.message.reply_text(
            "❌ Пожалуйста, введите корректную сумму.\n\n"
            "Примеры: 5.50, 10, 25.99\n\n"
            "Введите сумму чека:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
            ])
        )
        return ENTERING_AMOUNT
    except Exception as e:
        logger.error(f"Error in receipt_amount_received: {e}")
        await update.message.reply_text(
            "❌ Произошла ошибка. Пожалуйста, попробуйте снова:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
            ])
        )
        return ENTERING_AMOUNT

async def receipt_password_decision(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        query = update.callback_query
        await query.answer()
        
        if query.data == 'with_password':
            await query.edit_message_text("🔑 Введите пароль для чека:")
            return CREATING_RECEIPT
        elif query.data == 'without_password':
            # Clear any existing password from context
            if 'password' in context.user_data:
                del context.user_data['password']
            return await create_receipt_final(update, context, password=None)
        elif query.data == 'cancel':
            await query.edit_message_text("❌ Создание чека отменено.")
            return ConversationHandler.END
        else:
            return ConversationHandler.END
    except Exception as e:
        logger.error(f"Error in receipt_password_decision: {e}")
        return ConversationHandler.END

async def create_receipt_final(update: Update, context: ContextTypes.DEFAULT_TYPE, password: str = None) -> int:
    try:
        # Get the message object (either from update.message or update.callback_query)
        message = update.message or (update.callback_query.message if update.callback_query else None)
        if not message:
            logger.error("No message or callback query in update")
            return ConversationHandler.END

        # Handle password if provided via message
        if password is None and update.message:
            password = update.message.text.strip()
            if not password:
                await message.reply_text(
                    "❌ Пароль не может быть пустым.\n\n"
                    "Пожалуйста, введите пароль:",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
                    ])
                )
                return CREATING_RECEIPT
            
            if len(password) < 3:
                await message.reply_text(
                    "❌ Пароль слишком короткий (минимум 3 символа).\n\n"
                    "Пожалуйста, введите другой пароль:",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
                    ])
                )
                return CREATING_RECEIPT
        
        user_id = update.effective_user.id
        amount = context.user_data.get('receipt_amount')
        is_generate_check = context.user_data.get('is_generate_check', False)
        
        # Validate amount
        if not isinstance(amount, (int, float)) or amount <= 0:
            await message.reply_text(
                "❌ Неверная сумма чека. Пожалуйста, начните заново.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
            return ConversationHandler.END
        
        # Deduct balance for regular users
        if not is_generate_check:
            user = db.get_or_create_user(user_id)
            if user['balance'] < amount:
                await message.reply_text(
                    f"❌ Недостаточно средств на балансе.\n\n"
                    f"💰 Ваш баланс: ${user['balance']:.2f}\n"
                    f"💵 Требуется: ${amount:.2f}",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                    ])
                )
                return ConversationHandler.END
            
            # Deduct amount from balance
            db.update_balance(
                user_id=user_id,
                amount=-amount,
                transaction_type='receipt_create',
                description=f"Создание чека на ${amount:.2f}"
            )
        
        # Create receipt
        receipt = db.create_receipt(
            creator_id=user_id,
            amount=amount,
            password=password
        )
        
        if receipt is None:
            # Refund if creation failed and we deducted balance
            if not is_generate_check:
                db.update_balance(
                    user_id=user_id,
                    amount=amount,
                    transaction_type='receipt_create_refund',
                    description=f"Возврат за неудачное создание чека"
                )
            
            await message.reply_text(
                "❌ Произошла ошибка при создании чека. Пожалуйста, попробуйте снова.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
            return ConversationHandler.END
            
        # Create receipt link
        bot_username = (await context.bot.get_me()).username
        receipt_url = f"https://t.me/{bot_username}?start=receipt_{receipt['receipt_id']}"
        
        # Get updated balance
        updated_user = db.get_or_create_user(user_id)
    
        message_text = (
            "✅ Чек успешно создан!\n\n"
            f"💵 Сумма: ${amount:.2f}\n"
            f"🔑 Пароль: {'Да' if receipt['has_password'] else 'Нет'}\n"
        )
        
        if not is_generate_check:
            message_text += f"💰 Ваш баланс: ${updated_user['balance']:.2f}\n"
        
        message_text += (
            "\n🔗 Ссылка на чек (нажмите, чтобы скопировать):\n"
            f"`{receipt_url}`\n\n"
            "✉️ Отправьте эту ссылку получателю. При переходе по ней он сможет активировать чек."
        )
        
        # Clear the generate check flag
        if 'is_generate_check' in context.user_data:
            del context.user_data['is_generate_check']
        
        if update.message:
            await update.message.reply_text(
                message_text,
                parse_mode='Markdown',
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 Создать еще чек", callback_data='create_receipt')],
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
        else:
            await update.callback_query.edit_message_text(
                message_text,
                parse_mode='Markdown',
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 Создать еще чек", callback_data='create_receipt')],
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
        
        return ConversationHandler.END
        
    except Exception as e:
        logger.error(f"Error in create_receipt_final: {e}")
        try:
            msg = update.message or update.callback_query.message
            await msg.reply_text(
                "❌ Произошла ошибка при создании чека. Пожалуйста, попробуйте снова.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
        except Exception as e2:
            logger.error(f"Failed to send error message: {e2}")
        return ConversationHandler.END

# Receipt redemption flow
async def redeem_receipt_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    # Check if coming from deep link
    if context.args and context.args[0].startswith('receipt_'):
        receipt_id = context.args[0].replace('receipt_', '')
        context.user_data['receipt_id'] = receipt_id
        await query.edit_message_text("🔑 Введите пароль от чека (если требуется):")
        return REDEEMING_RECEIPT
    
    await query.edit_message_text("🔢 Введите ID чека для активации:")
    return REDEEMING_RECEIPT

async def redeem_receipt_final(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        user_id = update.effective_user.id
        
        # Handle auto-redeem (no password)
        is_auto_redeem = context.user_data.get('auto_redeem', False)
        
        if is_auto_redeem:
            receipt_id = context.user_data.get('receipt_id')
            password = None
            del context.user_data['auto_redeem']
        else:
            text = update.message.text.strip()
            
            # If we have a stored receipt_id, the text is the password
            if 'receipt_id' in context.user_data:
                receipt_id = context.user_data['receipt_id']
                password = text if text else None
            else:
                # Otherwise, the text is the receipt ID
                receipt_id = text
                password = None
        
        # Check if user is trying to redeem their own receipt
        receipt = db.get_receipt_info(receipt_id)
        if receipt and receipt.get('creator_id') == user_id:
            await update.message.reply_text(
                "❌ Вы не можете активировать собственный чек.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
            return ConversationHandler.END
        
        # Redeem receipt
        result = db.redeem_receipt(receipt_id, password)
        
        if result is None:
            await update.message.reply_text(
                "❌ Чек не найден, уже использован или неверный пароль.\n\n"
                "Проверьте правильность введенных данных и попробуйте снова.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Попробовать снова", callback_data='redeem_receipt')],
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
            # Clear receipt_id from context
            if 'receipt_id' in context.user_data:
                del context.user_data['receipt_id']
            return ConversationHandler.END
        
        if isinstance(result, dict) and 'error' in result:
            if result['error'] == 'invalid_password':
                await update.message.reply_text(
                    "❌ Неверный пароль.\n\n"
                    "Пожалуйста, попробуйте снова:",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
                    ])
                )
                return REDEEMING_RECEIPT
        
        # If we get here, redemption was successful
        amount = result['amount']
        creator_id = result.get('creator_id')
        receipt_id = result['receipt_id']
        
        # Update user balance
        db.update_balance(
            user_id=user_id,
            amount=amount,
            transaction_type='receipt_redeem',
            description=f"Активация чека {receipt_id}"
        )
        
        # Get updated balance
        updated_user = db.get_or_create_user(user_id)
        
        # Clear receipt_id from context
        if 'receipt_id' in context.user_data:
            del context.user_data['receipt_id']
        
        # Get activator username
        activator = update.effective_user
        activator_username = activator.username if activator.username else activator.first_name or "пользователь"
        activator_mention = f"@{activator_username}" if activator.username else activator_username
        
        # Notify receipt creator about activation
        if creator_id and creator_id != user_id:
            try:
                notification_text = (
                    f"📬 Ваш чек активировал {activator_mention}\n"
                    f"🆔 ID чека: `{receipt_id}`"
                )
                await context.bot.send_message(
                    chat_id=creator_id,
                    text=notification_text,
                    parse_mode='Markdown'
                )
            except Exception as notify_error:
                # If we can't send notification (user blocked bot, etc.), just log it
                logger.warning(f"Could not send activation notification to creator {creator_id}: {notify_error}")
        
        await update.message.reply_text(
            f"✅ Чек успешно активирован!\n\n"
            f"💰 Зачислено: ${amount:.2f}\n"
            f"💳 Ваш баланс: ${updated_user['balance']:.2f}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💳 Создать свой чек", callback_data='create_receipt')],
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
        
        return ConversationHandler.END
        
    except Exception as e:
        logger.error(f"Error in redeem_receipt_final: {e}")
        await update.message.reply_text(
            "❌ Произошла ошибка при активации чека.\n\n"
            "Пожалуйста, попробуйте снова.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
        return ConversationHandler.END

# My receipts view
async def show_my_receipts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    # Get user's receipts
    receipts = db.get_user_receipts(user_id, active_only=False)
    
    if not receipts:
        await query.edit_message_text(
            "📜 У вас пока нет созданных чеков.\n\n"
            "Создайте свой первый чек, чтобы отправлять деньги друзьям!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💳 Создать чек", callback_data='create_receipt')],
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
        return
    
    # Count active and inactive receipts
    active_receipts = [r for r in receipts if r['is_active']]
    inactive_receipts = [r for r in receipts if not r['is_active']]
    
    # Calculate total amounts (handle None values)
    active_amount = sum(r['amount'] if r['amount'] is not None else 0 for r in active_receipts)
    redeemed_amount = sum(r['amount'] if r['amount'] is not None else 0 for r in inactive_receipts)
    
    text = "📜 *Ваши чеки*\n\n"
    text += f"✅ Активных: {len(active_receipts)} (${active_amount:.2f})\n"
    text += f"✔️ Использовано: {len(inactive_receipts)} (${redeemed_amount:.2f})\n"
    text += f"📊 Всего создано: {len(receipts)}\n\n"
    
    if active_receipts:
        text += "*Активные чеки:*\n"
        for receipt in active_receipts[:5]:  # Show only first 5
            password_icon = "🔒" if receipt['has_password'] else "🔓"
            amount = receipt['amount'] if receipt['amount'] is not None else 0.0
            text += f"\n{password_icon} `{receipt['receipt_id']}`\n"
            text += f"   💵 ${amount:.2f}\n"
        
        if len(active_receipts) > 5:
            text += f"\n_...и еще {len(active_receipts) - 5} чеков_\n"
    
    keyboard = [[InlineKeyboardButton("💳 Создать новый чек", callback_data='create_receipt')]]
    
    if active_receipts:
        keyboard.append([InlineKeyboardButton("🗑️ Удалить все активные чеки", callback_data='delete_all_receipts')])
    
    keyboard.append([InlineKeyboardButton("🏠 В главное меню", callback_data='start')])
    
    await query.edit_message_text(
        text,
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# Receipt deletion functions
async def confirm_delete_all_receipts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    # Get active receipts count and amount
    receipts = db.get_user_receipts(user_id, active_only=True)
    
    if not receipts:
        await query.edit_message_text(
            "❌ У вас нет активных чеков для удаления.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
        return
    
    total_amount = sum(r['amount'] if r['amount'] is not None else 0 for r in receipts)
    
    await query.edit_message_text(
        f"⚠️ *Подтверждение удаления*\n\n"
        f"Вы уверены, что хотите удалить все активные чеки?\n\n"
        f"📊 Чеков: {len(receipts)}\n"
        f"💰 Сумма возврата: ${total_amount:.2f}\n\n"
        f"Деньги будут возвращены на ваш баланс.",
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Да, удалить все", callback_data='confirm_delete_all')],
            [InlineKeyboardButton("❌ Отмена", callback_data='my_receipts')]
        ])
    )

async def delete_all_receipts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    result = db.delete_all_active_receipts(user_id)
    
    if result['success']:
        await query.edit_message_text(
            f"✅ *Чеки успешно удалены!*\n\n"
            f"🗑️ Удалено чеков: {result['count']}\n"
            f"💰 Возвращено на баланс: ${result['amount']:.2f}\n\n"
            f"💳 Ваш новый баланс: ${db.get_or_create_user(user_id)['balance']:.2f}",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📊 Мой баланс", callback_data='my_balance')],
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
    else:
        error_messages = {
            'no_receipts': '❌ У вас нет активных чеков для удаления.',
            'database_error': '❌ Произошла ошибка при удалении чеков. Попробуйте позже.'
        }
        
        await query.edit_message_text(
            error_messages.get(result.get('error'), '❌ Неизвестная ошибка.'),
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )

async def delete_single_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    # Extract receipt_id from callback data
    receipt_id = query.data.replace('delete_receipt_', '')
    
    result = db.delete_receipt(receipt_id, user_id)
    
    if result['success']:
        await query.edit_message_text(
            f"✅ *Чек удален!*\n\n"
            f"🔑 ID: `{receipt_id}`\n"
            f"💰 Возвращено: ${result['amount']:.2f}\n\n"
            f"💳 Ваш новый баланс: ${db.get_or_create_user(user_id)['balance']:.2f}",
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📜 Мои чеки", callback_data='my_receipts')],
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
    else:
        error_messages = {
            'not_found': '❌ Чек не найден.',
            'not_owner': '❌ Вы не можете удалить чужой чек.',
            'already_used': '❌ Этот чек уже был использован.',
            'database_error': '❌ Произошла ошибка при удалении. Попробуйте позже.'
        }
        
        await query.edit_message_text(
            error_messages.get(result.get('error'), '❌ Неизвестная ошибка.'),
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📜 Мои чеки", callback_data='my_receipts')],
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )

# Balance management
async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    user = db.get_or_create_user(user_id)
    
    # Get user's receipts statistics
    receipts = db.get_user_receipts(user_id, active_only=False)
    active_receipts = [r for r in receipts if r['is_active']]
    active_amount = sum(r['amount'] if r['amount'] is not None else 0 for r in active_receipts)
    
    # Ensure balance is not None
    user_balance = user['balance'] if user['balance'] is not None else 0.0
    
    balance_text = (
        "💰 *Информация о балансе*\n\n"
        f"💳 *Доступно:* ${user_balance:.2f}\n"
        f"🔒 *В чеках:* ${active_amount:.2f}\n"
        f"📊 *Всего:* ${user_balance + active_amount:.2f}\n\n"
        f"{'✅ *Статус:* Верифицирован' if user['is_verified'] else '⏳ *Статус:* Не верифицирован'}\n\n"
    )
    
    if not user['is_verified']:
        balance_text += "💡 _Верификация позволяет пополнять баланс_\n"
    
    keyboard = [
        [InlineKeyboardButton("💸 Пополнить баланс", callback_data='topup_balance')],
        [InlineKeyboardButton("📜 Мои чеки", callback_data='my_receipts')],
        [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
    ]
    
    await query.edit_message_text(
        balance_text,
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def topup_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = db.get_or_create_user(query.from_user.id)
    
    if not user['is_verified']:
        await query.edit_message_text(
            "❌ *Пополнение недоступно*\n\n"
            "Только верифицированные пользователи могут пополнять баланс.\n\n"
            "📞 *Как получить верификацию:*\n"
            "• Свяжитесь с администратором\n"
            "• Укажите ваш ID: `{}`\n"
            "• Дождитесь подтверждения".format(query.from_user.id),
            parse_mode='Markdown',
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )
        return
    
    # In a real app, you would integrate with a payment gateway here
    await query.edit_message_text(
        "💳 *Пополнение баланса*\n\n"
        "✅ Ваш аккаунт верифицирован!\n\n"
        "📞 *Для пополнения:*\n"
        "1. Свяжитесь с администратором\n"
        "2. Укажите ваш ID: `{}`\n"
        "3. Сообщите желаемую сумму\n"
        "4. Дождитесь зачисления средств\n\n"
        "💡 _Средства поступят на баланс в течение нескольких минут после подтверждения_".format(query.from_user.id),
        parse_mode='Markdown',
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📊 Проверить баланс", callback_data='my_balance')],
            [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
        ])
    )

# Deep link handler
async def handle_deep_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle deep links from receipt URLs"""
    if not context.args:
        return await start(update, context)
    
    deep_link = context.args[0]
    
    if deep_link.startswith('receipt_'):
        receipt_id = deep_link.replace('receipt_', '')
        user_id = update.effective_user.id
        
        # Check if receipt exists and get its details
        receipt = db.get_receipt_info(receipt_id)
        
        if not receipt:
            await update.message.reply_text(
                "❌ Чек не найден или уже был активирован.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
            return ConversationHandler.END
        
        # Check if user is trying to redeem their own receipt
        if receipt.get('creator_id') == user_id:
            await update.message.reply_text(
                "❌ Вы не можете активировать собственный чек.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
                ])
            )
            return ConversationHandler.END
        
        context.user_data['receipt_id'] = receipt_id
        
        if receipt.get('has_password'):
            await update.message.reply_text(
                "🔑 Этот чек защищен паролем.\n\n"
                "Введите пароль для активации:",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("❌ Отмена", callback_data='cancel')]
                ])
            )
            return REDEEMING_RECEIPT
        else:
            # Auto-redeem if no password
            # Simulate a message with the receipt ID
            context.user_data['auto_redeem'] = True
            return await redeem_receipt_final(update, context)
    else:
        await start(update, context)
    
    return ConversationHandler.END

# Error handler
async def error(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.warning('Update "%s" caused error "%s"', update, context.error)
    
    if update.effective_message:
        await update.effective_message.reply_text(
            "❌ Произошла ошибка. Пожалуйста, попробуйте снова.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 В главное меню", callback_data='start')]
            ])
        )

# Main function
def main() -> None:
    try:
        # Configure application with better timeout settings
        application = (
            Application.builder()
            .token(BOT_TOKEN)
            .connect_timeout(30.0)
            .read_timeout(30.0)
            .write_timeout(30.0)
            .pool_timeout(30.0)
            .build()
        )

        # Add conversation handler for creating receipts
        conv_handler = ConversationHandler(
            entry_points=[
                CallbackQueryHandler(create_receipt_start, pattern='^create_receipt$'),
                CommandHandler(GENERATE_COMMAND, generate_check),
                CallbackQueryHandler(redeem_receipt_start, pattern='^redeem_receipt$')
            ],
            states={
                ENTERING_AMOUNT: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, receipt_amount_received),
                    CallbackQueryHandler(cancel, pattern='^cancel$')
                ],
                ENTERING_PASSWORD: [
                    CallbackQueryHandler(receipt_password_decision, pattern='^(with_password|without_password|cancel)$')
                ],
                CREATING_RECEIPT: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_receipt_final),
                    CallbackQueryHandler(cancel, pattern='^cancel$')
                ],
                REDEEMING_RECEIPT: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, redeem_receipt_final),
                    CallbackQueryHandler(cancel, pattern='^cancel$')
                ]
            },
            fallbacks=[
                CallbackQueryHandler(cancel, pattern='^cancel$'),
                CommandHandler('cancel', cancel),
                CommandHandler('start', start)
            ],
            allow_reentry=True,
            per_message=False,
            name="receipt_conversation"
        )
        
        # Add handlers in proper order (most specific first)
        # 1. Command handlers
        application.add_handler(CommandHandler("help", help_command))
        
        # 2. Conversation handler (must be before general handlers)
        application.add_handler(conv_handler)
        
        # 3. Deep link handler (for start with parameters)
        application.add_handler(CommandHandler("start", handle_deep_link))
        
        # 4. General button callbacks
        application.add_handler(CallbackQueryHandler(button))
        
        # 5. Error handler
        application.add_error_handler(error)
        
        # Start the Bot
        print("🤖 Bot is starting...")
        print(f"📝 Generate command: /{GENERATE_COMMAND}")
        print("✅ Bot is ready!")
        
        application.run_polling(
            drop_pending_updates=True,
            allowed_updates=Update.ALL_TYPES,
            close_loop=False
        )
    except Exception as e:
        logger.critical(f"Fatal error in main: {e}", exc_info=True)
        print(f"❌ A critical error occurred: {e}")
        print("🔄 Bot will restart in 5 seconds...")
        import time
        time.sleep(5)
        main()  # Restart the bot

if __name__ == '__main__':
    main()
