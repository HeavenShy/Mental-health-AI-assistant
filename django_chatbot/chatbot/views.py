from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.db.models import Avg
from google import genai
from google.genai import types
from .models import Chat, Evaluation, OrderIntent
from .services.flow import (
    want_to_buy_drug, is_valid_phone, is_valid_address,
    normalize_pay, generate_order_no, send_order_email, pay_display, PAY_HINT
)


from django.contrib import auth
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from .models import Chat, Evaluation

from django.utils import timezone

from .auto_tasks import run_evaluation_for_user
from .service import ask_AI
from .service import analyze_conversations
from .auto_tasks import trigger_auto_eval

Gemini_api_key = 'AIzaSyBJFFoPrvGMvCvw-G2kj6507W5gzpZ6MWU'
client = genai.Client(api_key=Gemini_api_key)


# Create your views here.
# @login_required
# def chatbot(request):
#     chats = Chat.objects.filter(
#         user=request.user) if request.user.is_authenticated else []
#
#     if request.method == 'POST':
#         message = request.POST.get('message')
#         response = ask_AI(message)
#
#         if request.user.is_authenticated:
#             chat = Chat(user=request.user, message=message,
#                         response=response, created_at=timezone.now())
#             chat.save()
#
#         return JsonResponse({'message': message, 'response': response})
#     return render(request, 'chatbot.html', {'chats': chats})

@login_required
def chatbot(request):
    chats = Chat.objects.filter(user=request.user).order_by("created_at")



    if request.method == 'POST':
        message = (request.POST.get('message') or "").strip()

        cancel_keywords = ("cancel", "stop order")

        if any(k in message.lower() for k in cancel_keywords):
            intent = OrderIntent.objects.filter(user=request.user).order_by("-updated_at").first()
            if intent and intent.step not in ("done", "cancel"):
                # save the intent record
                intent.step = "cancel"
                intent.save()
                reply = "Your ordering process has been cancelled. If you’d like to start again, just say 'I want to buy medicine'."

            else:
                reply = "There’s no active order to cancel."
            return JsonResponse({'message': message, 'response': reply})

        # --- Step 1: Get or create current order intent ---
        intent = OrderIntent.objects.filter(user=request.user).order_by("-updated_at").first()
        if not intent or intent.step in ("done", "cancel"):
            if want_to_buy_drug(message):
                intent = OrderIntent.objects.create(user=request.user, step="need_drug")
                reply = "Sure, I can help you create a medicine order. Please tell me the *drug name* first."
                return JsonResponse({'message': message, 'response': reply})
        else:
            # --- Step 2: Continue active order flow ---
            if intent.step == "need_drug":
                if not message:
                    reply = "Please tell me the drug name so I can proceed."
                    return JsonResponse({'message': message, 'response': reply})
                intent.drug_name = message
                intent.step = "need_address"
                intent.save()
                reply = "Got it. Please provide your *shipping address* (include city, street, and house number)."
                return JsonResponse({'message': message, 'response': reply})

            if intent.step == "need_address":
                if not is_valid_address(message):
                    reply = "That address seems incomplete. Please provide a more detailed address."
                    return JsonResponse({'message': message, 'response': reply})
                intent.address = message
                intent.step = "need_pay"
                intent.save()
                reply = f"Thanks. Please choose a *payment method*. {PAY_HINT}"
                return JsonResponse({'message': message, 'response': reply})

            if intent.step == "need_pay":
                code = normalize_pay(message)
                if not code:
                    reply = f"I couldn't recognize the payment method. {PAY_HINT}"
                    return JsonResponse({'message': message, 'response': reply})
                intent.pay_method = code
                intent.step = "need_phone"
                intent.save()
                reply = "Almost done! Please provide your *phone number* for delivery contact."
                return JsonResponse({'message': message, 'response': reply})

            if intent.step == "need_phone":
                if not is_valid_phone(message):
                    reply = "That phone number format doesn’t look valid. Please re-enter a correct phone number."
                    return JsonResponse({'message': message, 'response': reply})
                intent.phone = message
                intent.step = "confirm"
                intent.save()
                summary = (
                    f"Please confirm your order details:\n"
                    f"- Drug name: {intent.drug_name}\n"
                    f"- Address: {intent.address}\n"
                    f"- Payment: {pay_display(intent.pay_method)}\n"
                    f"- Phone: {intent.phone}\n\n"
                    "If everything is correct, reply **confirm**.\n"
                    "If you need to change something, say e.g. 'change address: <new address>'."
                )
                return JsonResponse({'message': message, 'response': summary})

            if intent.step == "confirm":
                low = message.lower()
                if "confirm" in low or "yes" in low or "ok" in low:
                    intent.order_no = generate_order_no()
                    intent.step = "done"
                    intent.save()

                    to_email = request.user.email or ""
                    if to_email:
                        try:
                            send_order_email(
                                to_email, intent.order_no,
                                intent.drug_name, intent.address,
                                intent.pay_method, intent.phone
                            )
                            mail_tip = f"The order details have been sent to your email: {to_email}"
                        except Exception:
                            mail_tip = "Email sending failed. Please check email settings."
                    else:
                        mail_tip = "Your account has no email bound, so the confirmation email could not be sent."

                    reply = (
                        f"✅ order created: {intent.order_no}\n"
                        f"Drug: {intent.drug_name}\n"
                        f"Address: {intent.address}\n"
                        f"Payment: {pay_display(intent.pay_method)}\n"
                        f"Phone: {intent.phone}\n\n"
                        f"{mail_tip}\n\n"
                        "Thank you for using our medication ordering service. Please use medication as directed by your doctor."
                    )
                    return JsonResponse({'message': message, 'response': reply})

                # Handle edits
                if message.lower().startswith("change address"):
                    new_addr = message.split(":", 1)[-1].strip()
                    if is_valid_address(new_addr):
                        intent.address = new_addr
                        intent.save()
                        return JsonResponse({'message': message, 'response': "Address updated. Please reply **confirm** if everything looks good."})
                    else:
                        return JsonResponse({'message': message, 'response': "That address still seems incomplete. Please provide a full address."})

                if message.lower().startswith("change drug"):
                    new_drug = message.split(":", 1)[-1].strip()
                    if new_drug:
                        intent.drug_name = new_drug
                        intent.save()
                        return JsonResponse({'message': message, 'response': "Drug name updated. Please reply **confirm** if correct."})
                    else:
                        return JsonResponse({'message': message, 'response': "Please specify the new drug name after 'change drug:'."})

                if message.lower().startswith("change pay"):
                    code = normalize_pay(message)
                    if code:
                        intent.pay_method = code
                        intent.save()
                        return JsonResponse({'message': message, 'response': f"Payment method updated to {pay_display(code)}. Please reply **confirm**."})
                    else:
                        return JsonResponse({'message': message, 'response': f"Unrecognized payment method. {PAY_HINT}"})

                if message.lower().startswith("change phone"):
                    new_phone = message.split(":", 1)[-1].strip()
                    if is_valid_phone(new_phone):
                        intent.phone = new_phone
                        intent.save()
                        return JsonResponse({'message': message, 'response': "Phone number updated. Please reply **confirm** if correct."})
                    else:
                        return JsonResponse({'message': message, 'response': "That phone number format is invalid. Please re-enter it."})

                return JsonResponse({'message': message, 'response': "Please reply **confirm** if the details are correct, or use 'change address/drug/pay/phone' to modify."})

        # --- Step 3: Normal AI chat ---
        if request.method == 'POST':
            message = request.POST.get('message')
            response = ask_AI(message)
            if request.user.is_authenticated:
                chat = Chat(user=request.user, message=message, response=response, created_at=timezone.now())
                chat.save()

                _ = trigger_auto_eval(request.user)
                return JsonResponse({'message': message, 'response': response})

    return render(request, 'chatbot.html', {'chats': chats})


@login_required
def evaluate(request):
    # Get the user's chat history
    chats = Chat.objects.filter(user=request.user).order_by(
        '-created_at')[:20]  # Get the most recent 20 chats

    if not chats:
        # If no chats found, redirect back with a message
        # In a real app, you'd use Django messages for this
        return render(request, 'chatbot.html', {'error_message': 'No conversation history found to evaluate.'})

    # Analyze the conversations
    analysis_result = analyze_conversations(chats)

    # Create a new evaluation record
    evaluation = Evaluation(
        user=request.user,
        analysis=analysis_result['analysis'],
        risk=analysis_result['risk'],
        risk_explanation=analysis_result['risk_explanation'],
        score=analysis_result.get('score'),
        created_at=timezone.now()
    )
    evaluation.save()

    # Redirect to the evaluation page
    return render(request, 'evaluation.html', {'evaluation': evaluation})


@login_required
def evaluation_history(request):
    # Get all evaluations for the current user
    evaluations = Evaluation.objects.filter(
        user=request.user).order_by('-created_at')
    return render(request, 'evaluation_history.html', {'evaluations': evaluations})


@login_required
def view_evaluation(request, evaluation_id):
    # Get the specific evaluation
    evaluation = get_object_or_404(
        Evaluation, id=evaluation_id, user=request.user)
    return render(request, 'view_evaluation.html', {'evaluation': evaluation})


@login_required
def evaluation_trend(request):
    return render(request, 'evaluation_trend.html')


@login_required
def evaluation_trend_data(request):
    # Last 7 days including today
    end = timezone.now().date()
    start = end - timezone.timedelta(days=6)
    qs = (Evaluation.objects
          .filter(user=request.user, created_at__date__range=(start, end), score__isnull=False)
          .values('created_at__date')
          .annotate(avg_score=Avg('score'))
          .order_by('created_at__date'))

    # Ensure all days are present
    day_to_score = {item['created_at__date']: round(
        item['avg_score'], 2) for item in qs}
    labels = []
    data = []
    for i in range(7):
        day = start + timezone.timedelta(days=i)
        labels.append(day.strftime('%m-%d'))
        data.append(day_to_score.get(day, None))

    return JsonResponse({
        'labels': labels,
        'data': data,
    })


def login(request):
    # If user is already authenticated, redirect to chatbot
    if request.user.is_authenticated:
        return redirect('chatbot')

    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = auth.authenticate(request, username=username, password=password)
        if user is not None:
            auth.login(request, user)
            return redirect('chatbot')
        else:
            error_message = 'Invalid username or password'
            return render(request, 'login.html', {'error_message': error_message})
    else:
        return render(request, 'login.html')


def register(request):
    # If user is already authenticated, redirect to chatbot
    if request.user.is_authenticated:
        return redirect('chatbot')

    if request.method == 'POST':
        username = request.POST['username']
        email = request.POST['email']
        password1 = request.POST['password1']
        password2 = request.POST['password2']

        if password1 == password2:
            try:
                user = User.objects.create_user(username, email, password1)
                user.save()
                auth.login(request, user)
                return redirect('chatbot')
            except:
                error_message = 'Error creating account'
                return render(request, 'register.html', {'error_message': error_message})
        else:
            error_message = 'Password dont match'
            return render(request, 'register.html', {'error_message': error_message})
    return render(request, 'register.html')


def logout(request):
    auth.logout(request)
    return redirect('login')
