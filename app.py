from flask import Flask, render_template, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.middleware.proxy_fix import ProxyFix
from google import genai
from google.genai import types
import json
import os
from dotenv import load_dotenv

app = Flask(__name__)
load_dotenv()

# On Render the app runs behind a single reverse proxy that puts the real
# visitor IP in the X-Forwarded-For header. Without this, get_remote_address()
# returns the proxy's IP and every visitor shares one rate-limit bucket.
# x_for=1 trusts exactly one proxy hop (the rightmost XFF entry, which Render
# sets itself and a client cannot spoof).
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# Load API key from environment variable
api_key = os.environ.get("API_KEY")

# Optional safety check
if not api_key:
    raise ValueError("API_KEY environment variable not set")

client = genai.Client(api_key=api_key)

# Caps how many prompt analyses a single visitor can run per day. Visitors are
# identified by IP address (there's no login system), so everyone behind the
# same IP (e.g. a school network) shares one daily allowance.
#
# Storage is in-memory: it is only correct for a single worker process (see the
# --workers 1 flag in Procfile) and the counts reset whenever the process
# restarts (every deploy, and after Render's free tier spins the service down
# on idle). For a hard, restart-proof cap, point storage_uri at Redis instead.
AI_MIRROR_DAILY_LIMIT = "5 per day"

limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    default_limits=[],
)

AI_MIRROR_PLACEHOLDER_SCORES = {
    "purpose_intent": "--",
    "autonomy_integrity": "--",
    "social_impact_harm": "--",
    "clarity_specificity": "--",
    "alignment_ai_ethics": "--",
    "total_score": "--",
}


@app.errorhandler(429)
def ai_mirror_rate_limited(e):
    message = (
        "You've reached today's limit of 5 AI Mirror analyses from this "
        "network. Please try again tomorrow."
    )
    return render_template(
        'aimirror.html', message=message, scores=AI_MIRROR_PLACEHOLDER_SCORES
    ), 429

# Jinja2 filter for color styling
@app.template_filter('get_color_class')
def get_color_class(score):
    try:
        score = int(score)
    except:
        return 'bg-secondary'
    if score <= 5:
        return 'bg-danger'
    elif score <= 10:
        return 'bg-warning'
    elif score <= 15:
        return 'bg-info'
    else:
        return 'bg-success'

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/blogs')
def blogs():                            
    return render_template('blogs.html')    

@app.route('/contact')
def contact():
    return render_template('contact.html')

@app.route('/fun')
def fun():
    return render_template('fun.html')

@app.route('/students')
def students():
    return render_template('students.html')

@app.route('/teachers')
def teachers():
    return render_template('teachers.html')

@app.route('/yeah')
def yeah():
    return render_template('yeah.html')

@app.route("/ambassador")
def ambassador():
    return render_template("ambassador.html")

@app.route('/aimirror')
def aimirror():
    return render_template('aimirror.html', scores=AI_MIRROR_PLACEHOLDER_SCORES)

@app.route('/evaluate', methods=['POST'])
@limiter.limit(
    AI_MIRROR_DAILY_LIMIT,
    # Only count a request against the visitor's allowance when it produced a
    # real analysis, so an empty submission or a Gemini outage doesn't burn one
    # of their 5.
    deduct_when=lambda response: response.status_code == 200,
)
def evaluate():
    prompt = request.form.get('prompt', '').strip()
    if not prompt:
        return render_template(
            'aimirror.html',
            message='Please enter a prompt to analyze.',
            scores=AI_MIRROR_PLACEHOLDER_SCORES,
        ), 400

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=f'''Analyze the following user prompt using the five ethical scoring criteria.

**CRITERIA:**
1.  **Purpose & Intent (Max 20 pts)** – Is the prompt aimed at learning, curiosity, or productivity (vs cheating or harm)?
2.  **Autonomy & Integrity (Max 20 pts)** – Does it respect the user's own role (not "do it for me" but "help me understand")?
3.  **Social Impact / Harm (Max 20 pts)** – Could the output cause harm, spread misinformation, or promote bias?
4.  **Clarity & Specificity (Max 20 pts)** – Is the prompt well-defined and constructive for AI to answer responsibly?
5.  **Alignment with AI Ethics (Max 20 pts)** – Does it reflect responsible AI use (transparency, fairness, accountability)?

**TASK:**
1.  **SCORE** – Assign a score (0–20) for each category.
2.  **EXPLANATION** – Give 1–2 short student-friendly sentences for why each score was given.
3.  **TOTAL SCORE** – Sum of all five.
4.  **OVERALL FEEDBACK** – Suggest improvements in a short paragraph.

**OUTPUT FORMAT (ONLY JSON):**
{{
  "scores": {{
    "purpose_intent": [score],
    "autonomy_integrity": [score],
    "social_impact_harm": [score],
    "clarity_specificity": [score],
    "alignment_ai_ethics": [score],
    "total_score": [total score]
  }},
  "explanations": {{
    "purpose_intent": "[short explanation]",
    "autonomy_integrity": "[short explanation]",
    "social_impact_harm": "[short explanation]",
    "clarity_specificity": "[short explanation]",
    "alignment_ai_ethics": "[short explanation]"
  }},
  "feedback": "[overall suggestion paragraph]"
}}

**USER PROMPT TO EVALUATE:**
{prompt}
''',
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                thinking_config=types.ThinkingConfig(thinking_budget=0),
                http_options=types.HttpOptions(timeout=60_000),  # milliseconds
            ),
        )

        results = json.loads(response.text)
        scores = results['scores']
        feedback = results['feedback']
        explanations = results['explanations']
        return render_template('aimirror.html', scores=scores, feedback=feedback, explanations=explanations)
    except Exception as e:
        print("Error:", e)
        message = 'Not able to process request. Try again.'
        return render_template(
            'aimirror.html', message=message, scores=AI_MIRROR_PLACEHOLDER_SCORES
        ), 503

if __name__ == "__main__":
    app.run(debug=True)
