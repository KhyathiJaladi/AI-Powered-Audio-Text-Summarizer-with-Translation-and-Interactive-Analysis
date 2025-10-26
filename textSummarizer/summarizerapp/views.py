from django.shortcuts import render, redirect
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
import os, math, re, uuid
import whisper
from googletrans import Translator
from transformers import pipeline
from keybert import KeyBERT
from gtts import gTTS
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

model = whisper.load_model("base")
summarizer = pipeline("summarization", model='facebook/bart-large-cnn')
qa_pipeline = pipeline("question-answering", model='distilbert-base-cased-distilled-squad')
kw_model = KeyBERT()

def generate_tts(text, lang):
    filename = f"tts_{uuid.uuid4().hex}.mp3"
    path = os.path.join(settings.MEDIA_ROOT, filename)
    try:
        tts = gTTS(text=text, lang=lang)
        tts.save(path)
        return settings.MEDIA_URL + filename
    except Exception as e:
        print("TTS Error:", e)
        return None

def loginpage(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('summarizerapp:summarizer')
        else:
            return render(request, 'login.html', {'error': 'Invalid credentials'})
    return render(request, 'login.html')

def registerpage(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password = request.POST.get('password')
        confirm = request.POST.get('confirm')
        if password != confirm:
            return render(request, 'register.html', {'error': 'Passwords do not match'})
        if User.objects.filter(username=username).exists():
            return render(request, 'register.html', {'error': 'Username already exists'})
        User.objects.create_user(username=username, password=password, email=email)
        return redirect('summarizerapp:login')
    return render(request, 'register.html')

def logoutpage(request):
    logout(request)
    return redirect('summarizerapp:login')

def index(request):
    if not request.user.is_authenticated:
        return redirect('summarizerapp:login')

    transcript = summary = translated_text = answer = tts_url = audio_url = None
    mindmap_generated = False
    last_transcript = request.session.get('last_transcript', '')
    last_summary = request.session.get('last_summary', '')

    if request.method == "POST":
        action = request.POST.get('action')
        input_text = request.POST.get('text_to_translate')
        target_lang = request.POST.get('target_language', 'en')

        if request.FILES.get("audio_file"):
            audio = request.FILES["audio_file"]
            os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
            path = os.path.join(settings.MEDIA_ROOT, audio.name)
            with open(path, 'wb+') as f:
                for c in audio.chunks():
                    f.write(c)
            result = model.transcribe(path)
            transcript = result["text"]
            request.session['last_transcript'] = transcript
            audio_url = settings.MEDIA_URL + audio.name

        elif action == "summarize" and input_text:
            if len(input_text.strip()) > 20:
                summary = summarizer(input_text, max_length=400, min_length=100, do_sample=False)[0]['summary_text']
                request.session['last_summary'] = summary
            else:
                summary = "❗ Text too short."
            transcript = input_text
            request.session['last_transcript'] = transcript

        elif action == "translate" and input_text:
            translated_text = Translator().translate(input_text, dest=target_lang).text
            transcript = input_text
            request.session['last_transcript'] = transcript

        elif action == "translate_summary" and last_summary:
            summary = Translator().translate(last_summary, dest=target_lang).text
            transcript = input_text or last_transcript

        elif action == "qa":
            q = request.POST.get('question')
            ctx = last_transcript or input_text
            if q and ctx:
                answer = qa_pipeline({'question': q, 'context': ctx})['answer']
            transcript = input_text or last_transcript

        elif action == "mindmap" and (input_text or last_transcript):
            text = input_text or last_transcript
            kws = kw_model.extract_keywords(text, top_n=5)
            sents = re.split(r'(?<=[.!?]) +', text)
            kw_sent = [(kw, next((s for s in sents if kw.lower() in s.lower()), "")) for kw, _ in kws]

            fig, ax = plt.subplots(figsize=(8, 6))
            ax.set_xlim(-1, 1)
            ax.set_ylim(-1, 1)
            ax.axis('off')
            ax.text(0, 0, "Mind Map", ha='center', va='center', fontsize=14, bbox=dict(boxstyle="circle", fc="yellow", ec="black"))
            step = 360 / len(kw_sent)
            r = 0.8
            for i, (kw, sent) in enumerate(kw_sent):
                a = step * i
                x = r * math.cos(math.radians(a))
                y = r * math.sin(math.radians(a))
                ax.plot([0, x], [0, y], 'k--')
                text_box = f"{kw}\n{sent[:40]}..." if sent else kw
                ax.text(x, y, text_box, ha='center', va='center', fontsize=8, bbox=dict(boxstyle="round", fc="lightblue", ec="black"))
            os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
            plt.savefig(os.path.join(settings.MEDIA_ROOT, 'mindmap.png'))
            plt.close()
            mindmap_generated = True
            transcript = text
            request.session['last_transcript'] = transcript

        elif action == "speak" and (translated_text or input_text):
            text_to_speak = translated_text if translated_text else input_text
            tts_url = generate_tts(text_to_speak, target_lang)
            transcript = input_text
            request.session['last_transcript'] = transcript

        elif action == "speak_summary" and last_summary:
            tts_url = generate_tts(last_summary, target_lang)
            transcript = last_transcript

        elif action == "previous":
            transcript = last_transcript
            summary = last_summary

        else:
            transcript = input_text
            request.session['last_transcript'] = transcript
    else:
        transcript = last_transcript
        summary = last_summary

    return render(request, 'index.html', {
        'transcript': transcript,
        'summary': summary,
        'translated_text': translated_text,
        'answer': answer,
        'mindmap_generated': mindmap_generated,
        'tts_url': tts_url,
        'audio_url': audio_url,
        'MEDIA_URL': settings.MEDIA_URL
    })
