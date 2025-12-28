# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, jsonify, send_from_directory
from recipe_parser import load_recipes_from_folder
import random
import re
import unicodedata
import os
import time

app = Flask(__name__)

# ---------------- CONFIG ----------------
DATA_FOLDER = './data'
IMAGE_FOLDER = './images'
os.makedirs(DATA_FOLDER, exist_ok=True)
os.makedirs(IMAGE_FOLDER, exist_ok=True)

# ---------------- DOMAIN KNOWLEDGE ----------------
PROTEIN_MAP = {
    "bo": ["bo"],
    "ca": ["ca"],
    "thit": ["thit", "heo", "cha"],   # bun cha is pork
    "heo": ["thit", "heo", "cha"]
}

# ---------------- UTILITIES ----------------
def remove_accents(text):
    if not text:
        return ""
    text = unicodedata.normalize('NFD', text)
    text = ''.join(c for c in text if unicodedata.category(c) != 'Mn')
    return text.replace('đ', 'd').replace('Đ', 'D')

def tokenize(text):
    return re.findall(r'\b[a-z]+\b', remove_accents(text.lower()))

def format_recipe_to_antlr(data):
    content = f"RECIPE: {data['name']}\n"
    content += f"IMAGE: {data.get('image', 'default.jpg')}\n"
    content += f"REGION: {data['region']}\n"
    content += f"TIME: {data['time']}\n"
    content += f"SERVINGS: {data['servings']}\n"
    content += f"CALORIES: {data['calories']}\n"
    content += f"DIFFICULTY: {data['difficulty']}\n"
    content += f"CATEGORY: {data['category']}\n"
    content += f"TAGS: {data['tags']}\n\n"

    content += "INGREDIENTS:\n"
    for ing in data['ingredients'].split('\n'):
        if ing.strip():
            content += f"- {ing.strip()}\n"

    content += "\nSTEPS:\n"
    for step in data['steps'].split('\n'):
        if step.strip():
            content += f"- {step.strip()}\n"

    return content

# ---------------- LOAD DATA ----------------
recipes = load_recipes_from_folder(DATA_FOLDER)

# ---------------- CHATBOT ----------------
class RecipeChatbot:
    def __init__(self, recipes):
        self.recipes = recipes

    def reload_data(self, recipes):
        self.recipes = recipes

    # ---------------- SEARCH ENGINE ----------------
    def find_recipes(self, user_input):
        query = remove_accents(user_input.lower().strip())
        results = []

        for r in self.recipes:
            name_tokens = tokenize(r['name'])
            ing_tokens = tokenize(" ".join(r['ingredients']))

            #  KHO → cá kho + thịt kho
            if query == "kho":
                if "kho" in name_tokens:
                    results.append(r)
                continue

            #  CA → fish only (exclude fish sauce)
            if query == "ca":
                if "ca" in name_tokens:
                    results.append(r)
                elif "ca" in ing_tokens and not ("nuoc" in ing_tokens and "mam" in ing_tokens):
                    results.append(r)
                continue

            #  PROTEIN SEARCH
            if query in PROTEIN_MAP:
                if any(p in name_tokens or p in ing_tokens for p in PROTEIN_MAP[query]):
                    results.append(r)
                continue

            #  DEFAULT TOKEN MATCH
            if query in name_tokens or query in ing_tokens:
                results.append(r)

        return results

    # ---------------- RESPONSE LOGIC ----------------
    def generate_response(self, user_input):
        raw_query = user_input.lower().strip()
        query = remove_accents(raw_query)

        #  DIRECT NAME MATCH (ONLY FOR MULTI-WORD QUERIES)
        if len(query.split()) >= 2:
            for recipe in self.recipes:
                recipe_name_clean = remove_accents(recipe['name'].lower())
                if query in recipe_name_clean:
                    return {
                        'type': 'recipe',
                        'text': f"🍲 Making {recipe['name']}:",
                        'recipe': recipe
                    }

        #  GREETING
        if any(w in query for w in ['hi', 'hello', 'chao', 'xin chao']):
            return {
                'type': 'greeting',
                'text': "Hello! 👋 What would you like to cook?"
            }

        #  RANDOM
        if any(w in query for w in ['random', 'goi y', 'bat ky']):
            recipe = random.choice(self.recipes)
            return {
                'type': 'recipe',
                'text': "🎉 Today, try this recipe:",
                'recipe': recipe
            }

        #  CALORIES
        if 'calo' in query or 'calories' in query:
            nums = re.findall(r'\d+', query)
            if nums:
                limit = int(nums[0])
                matches = [r for r in self.recipes if r.get('calories', 9999) <= limit]
                if matches:
                    return {
                        'type': 'multiple',
                        'text': f"🥗 Recipes under {limit} calories:",
                        'recipes': matches[:5]
                    }

        #  KEYWORD SEARCH (bo, ca, kho, thit...)
        matches = self.find_recipes(user_input)

        if not matches:
            return {
                'type': 'not_found',
                'text': f"No recipe found for '{user_input}'."
            }

        if len(matches) == 1:
            return {
                'type': 'recipe',
                'text': "✨ Found this recipe:",
                'recipe': matches[0]
            }

        return {
            'type': 'multiple',
            'text': f"🔍 Found {len(matches)} recipes:",
            'recipes': matches
        }

# ---------------- INIT BOT ----------------
chatbot = RecipeChatbot(recipes)

# ---------------- ROUTES ----------------
@app.route('/')
def index():
    return render_template('index.html', recipe_count=len(recipes))

@app.route('/chat')
def chat_page():
    return render_template('chat.html')

@app.route('/images/<path:filename>')
def serve_images(filename):
    return send_from_directory(IMAGE_FOLDER, filename)

@app.route('/api/chat', methods=['POST'])
def chat():
    data = request.json
    return jsonify(chatbot.generate_response(data.get('message', '')))

@app.route('/api/add_recipe', methods=['POST'])
def add_recipe():
    try:
        data = request.form.to_dict()
        img = 'default.jpg'

        if 'image_file' in request.files:
            f = request.files['image_file']
            if f and f.filename:
                ext = f.filename.rsplit('.', 1)[-1]
                safe_name = remove_accents(data['name']).lower().replace(' ', '_')
                img = f"{safe_name}_{int(time.time())}.{ext}"
                f.save(os.path.join(IMAGE_FOLDER, img))

        data['image'] = img
        path = os.path.join(
            DATA_FOLDER,
            f"{remove_accents(data['name']).lower().replace(' ', '_')}_{int(time.time())}.txt"
        )

        with open(path, 'w', encoding='utf-8') as f:
            f.write(format_recipe_to_antlr(data))

        global recipes
        recipes = load_recipes_from_folder(DATA_FOLDER)
        chatbot.reload_data(recipes)

        return jsonify({'status': 'success'})

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)})

# ---------------- RUN ----------------
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
