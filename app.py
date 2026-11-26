
import os
import re
from collections import Counter
from datetime import datetime

import pandas as pd
import plotly.express as px
from dotenv import load_dotenv
from flask import Flask, request, redirect, render_template_string, flash
from pymongo import MongoClient
from pymongo.errors import PyMongoError

# -------------------- APP SETUP --------------------

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "student-project-secret-key")

MONGO_URI = os.getenv("MONGO_URI")

client = None
db = None
lost_collection = None
found_collection = None
matches_collection = None

if MONGO_URI:
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")

        db = client["LostFoundDB"]
        lost_collection = db["LostReports"]
        found_collection = db["FoundReports"]
        matches_collection = db["MatchResults"]

        print("MongoDB Atlas connected successfully!")

    except PyMongoError as error:
        print("MongoDB connection error:", error)

# -------------------- MATCHING LOGIC --------------------

def get_words(text):
    """Convert a description into simple lowercase words."""
    return set(re.findall(r"\b[a-z0-9]+\b", str(text).lower()))


def calculate_similarity(lost_item, found_item):
    """Calculate a simple description and location similarity score."""

    lost_words = get_words(lost_item.get("description", ""))
    found_words = get_words(found_item.get("description", ""))

    if lost_words or found_words:
        common_words = lost_words.intersection(found_words)
        all_words = lost_words.union(found_words)
        description_score = len(common_words) / len(all_words) if all_words else 0
    else:
        description_score = 0

    lost_location = str(lost_item.get("location", "")).strip().lower()
    found_location = str(found_item.get("location", "")).strip().lower()

    location_score = (
        1 if lost_location and lost_location == found_location else 0
    )

    score = 100 * (
        0.6 * description_score + 0.4 * location_score
    )

    return round(score, 1)


def find_matches(report, opposite_collection, report_type):
    """Find possible reports of the same category."""

    category = str(report.get("category", "")).strip().lower()
    possible_matches = list(opposite_collection.find({
        "category": {
            "$regex": "^" + re.escape(category) + "$",
            "$options": "i"
        }
    }).limit(100))

    for item in possible_matches:
        if item.get("_id") == report.get("_id"):
            continue

        if report_type == "Lost":
            lost_item = report
            found_item = item
        else:
            lost_item = item
            found_item = report

        score = calculate_similarity(lost_item, found_item)

        # Store only reasonably similar potential matches.
        if score >= 20:
            existing = matches_collection.find_one({
                "lost_id": lost_item["_id"],
                "found_id": found_item["_id"]
            })

            if not existing:
                matches_collection.insert_one({
                    "lost_id": lost_item["_id"],
                    "found_id": found_item["_id"],
                    "item_name": lost_item.get("item_name", "Unknown item"),
                    "category": lost_item.get("category", "Other"),
                    "location": lost_item.get("location", "Unknown"),
                    "similarity": score,
                    "created_at": datetime.now()
                })


# -------------------- HELPER FUNCTIONS --------------------

def safe_count(collection):
    try:
        return collection.count_documents({})
    except PyMongoError:
        return 0


def format_date(value):
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y, %I:%M %p")
    return "Date unavailable"


def make_chart(fig, include_js=False):
    return fig.to_html(
        full_html=False,
        include_plotlyjs="cdn" if include_js else False,
        config={"displayModeBar": False, "responsive": True}
    )


def empty_chart(message):
    return (
        '<div class="empty-chart">'
        '<span>📊</span>'
        f"<p>{message}</p>"
        "</div>"
    )


# -------------------- DASHBOARD DESIGN --------------------

PAGE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Findly | Lost & Found Analytics</title>

    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap" rel="stylesheet">

    <style>
        :root {
            --bg: #f5f6fc;
            --card: #ffffff;
            --ink: #202344;
            --muted: #8589a8;
            --purple: #7357f5;
            --purple-light: #f0edff;
            --blue: #4b9cf5;
            --green: #19b88a;
            --orange: #ffad62;
            --border: #ececf5;
            --shadow: 0 8px 30px rgba(48, 45, 100, 0.055);
        }

        * { box-sizing: border-box; }

        body {
            margin: 0;
            background: var(--bg);
            color: var(--ink);
            font-family: 'DM Sans', sans-serif;
        }

        h1, h2, h3, h4 {
            font-family: 'Plus Jakarta Sans', sans-serif;
            margin-top: 0;
        }

        .layout {
            display: flex;
            min-height: 100vh;
        }

        .sidebar {
            width: 245px;
            background: #fff;
            border-right: 1px solid var(--border);
            padding: 28px 18px;
            flex-shrink: 0;
        }

        .brand {
            display: flex;
            align-items: center;
            gap: 11px;
            padding: 0 10px;
            margin-bottom: 42px;
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-size: 22px;
            font-weight: 800;
        }

        .brand-icon {
            width: 43px;
            height: 43px;
            display: grid;
            place-items: center;
            color: #fff;
            border-radius: 14px;
            background: linear-gradient(135deg, #8b6cff, #4b9cf5);
            box-shadow: 0 7px 18px #8b6cff40;
            font-size: 23px;
        }

        .brand span { color: var(--purple); }

        .nav-label {
            padding: 0 12px;
            color: #a4a6bf;
            font-size: 10px;
            letter-spacing: 1.8px;
            font-weight: 700;
            margin-bottom: 13px;
        }

        .nav-item {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 13px 14px;
            margin: 5px 0;
            color: #747895;
            font-size: 13px;
            border-radius: 12px;
            text-decoration: none;
        }

        .nav-item.active {
            color: var(--purple);
            background: var(--purple-light);
            font-weight: 700;
        }

        .nav-icon { font-size: 17px; }

        .sidebar-note {
            margin: 55px 4px 0;
            padding: 18px;
            border-radius: 17px;
            background: linear-gradient(145deg, #f1edff, #eaf5ff);
        }

        .sidebar-note strong {
            display: block;
            font-size: 13px;
            margin-bottom: 7px;
        }

        .sidebar-note p {
            font-size: 11px;
            line-height: 1.7;
            color: #777c9a;
            margin: 0;
        }

        .main {
            flex: 1;
            min-width: 0;
            padding: 30px 34px 40px;
        }

        .topbar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 15px;
            margin-bottom: 27px;
        }

        .eyebrow {
            color: var(--purple);
            font-size: 11px;
            letter-spacing: 1.6px;
            font-weight: 700;
            text-transform: uppercase;
            margin-bottom: 8px;
        }

        .topbar h1 {
            font-size: clamp(22px, 3vw, 30px);
            margin-bottom: 7px;
            letter-spacing: -1px;
        }

        .subtitle {
            font-size: 13px;
            color: var(--muted);
            line-height: 1.6;
        }

        .live-pill {
            white-space: nowrap;
            padding: 10px 14px;
            background: #fff;
            border: 1px solid var(--border);
            border-radius: 30px;
            color: #626784;
            font-size: 11px;
            font-weight: 700;
        }

        .live-dot {
            display: inline-block;
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: var(--green);
            margin-right: 7px;
        }

        .hero {
            position: relative;
            overflow: hidden;
            padding: 29px 31px;
            border-radius: 22px;
            color: #fff;
            background: linear-gradient(115deg, #7455ef, #6979f8 60%, #51a6f4);
            box-shadow: 0 13px 32px #7455ef25;
            margin-bottom: 24px;
        }

        .hero::after {
            content: "✦";
            position: absolute;
            right: 8%;
            top: -46px;
            font-size: 190px;
            color: #ffffff12;
            transform: rotate(15deg);
        }

        .hero h2 {
            font-size: 22px;
            margin-bottom: 10px;
            position: relative;
            z-index: 1;
        }

        .hero p {
            max-width: 590px;
            color: #f1efff;
            line-height: 1.7;
            font-size: 13px;
            margin: 0 0 18px;
            position: relative;
            z-index: 1;
        }

        .hero-link {
            display: inline-block;
            position: relative;
            z-index: 1;
            text-decoration: none;
            padding: 10px 15px;
            border-radius: 10px;
            background: #fff;
            color: #654ce5;
            font-size: 12px;
            font-weight: 700;
        }

        .stats {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 17px;
            margin-bottom: 25px;
        }

        .stat-card {
            background: var(--card);
            border: 1px solid #efeff7;
            box-shadow: var(--shadow);
            padding: 21px;
            border-radius: 18px;
            min-width: 0;
        }

        .stat-top {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            margin-bottom: 19px;
        }

        .stat-label {
            color: var(--muted);
            font-size: 12px;
            font-weight: 600;
        }

        .stat-icon {
            width: 38px;
            height: 38px;
            border-radius: 12px;
            display: grid;
            place-items: center;
            font-size: 18px;
        }

        .purple-bg { background: #f0edff; }
        .blue-bg { background: #eaf4ff; }
        .green-bg { background: #e6faf3; }
        .orange-bg { background: #fff2e7; }

        .stat-number {
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-size: 30px;
            font-weight: 800;
            letter-spacing: -1px;
        }

        .stat-foot {
            margin-top: 8px;
            color: #999cb3;
            font-size: 10px;
        }

        .section-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            margin: 28px 0 15px;
        }

        .section-head h2 {
            font-size: 17px;
            margin: 0;
        }

        .section-head p {
            color: var(--muted);
            font-size: 11px;
            margin: 6px 0 0;
        }

        .chart-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 18px;
        }

        .panel {
            background: #fff;
            border: 1px solid #efeff7;
            border-radius: 18px;
            box-shadow: var(--shadow);
            padding: 21px;
            min-width: 0;
        }

        .panel h3 {
            font-size: 14px;
            margin-bottom: 5px;
        }

        .panel-subtitle {
            color: var(--muted);
            font-size: 11px;
            line-height: 1.6;
        }

        .chart {
            width: 100%;
            min-width: 0;
            margin-top: 10px;
        }

        .chart .plotly-graph-div { width: 100% !important; }

        .empty-chart {
            min-height: 170px;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-direction: column;
            color: var(--muted);
            font-size: 12px;
        }

        .empty-chart span { font-size: 32px; }

        .form-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 18px;
            margin-bottom: 24px;
        }

        .form-panel { padding: 23px; }

        .form-title {
            display: flex;
            align-items: center;
            gap: 12px;
            margin-bottom: 20px;
        }

        .form-title .stat-icon {
            width: 43px;
            height: 43px;
        }

        .form-title h3 {
            font-size: 15px;
            margin: 0 0 5px;
        }

        .form-title p {
            font-size: 11px;
            color: var(--muted);
            margin: 0;
        }

        label {
            display: block;
            font-size: 11px;
            color: #666b8b;
            font-weight: 700;
            margin-bottom: 7px;
        }

        input, select, textarea {
            display: block;
            width: 100%;
            padding: 12px 13px;
            border: 1px solid #e7e8f1;
            border-radius: 10px;
            background: #fbfbfe;
            color: var(--ink);
            font-family: inherit;
            font-size: 12px;
            outline: none;
            margin-bottom: 15px;
        }

        input:focus, select:focus, textarea:focus {
            border-color: #9d8cff;
            box-shadow: 0 0 0 3px #8b6cff18;
        }

        textarea {
            resize: vertical;
            min-height: 78px;
        }

        .submit-btn {
            width: 100%;
            border: 0;
            border-radius: 11px;
            padding: 13px 16px;
            color: white;
            font-family: inherit;
            font-weight: 700;
            font-size: 12px;
            cursor: pointer;
            background: linear-gradient(100deg, #7859f6, #5b91f8);
            box-shadow: 0 7px 17px #7859f625;
            transition: transform .2s, opacity .2s;
        }

        .submit-btn:hover {
            transform: translateY(-2px);
            opacity: .95;
        }

        .submit-found {
            background: linear-gradient(100deg, #13ad89, #4cc5a0);
            box-shadow: 0 7px 17px #13ad8920;
        }

        .table-wrap { overflow-x: auto; }

        table {
            width: 100%;
            border-collapse: collapse;
            font-size: 12px;
            min-width: 490px;
        }

        th {
            text-align: left;
            color: #9699b2;
            font-size: 10px;
            text-transform: uppercase;
            letter-spacing: .8px;
            padding: 13px 11px;
            background: #fafaff;
        }

        td {
            padding: 15px 11px;
            border-bottom: 1px solid #f0f0f7;
            color: #5d6280;
        }

        tbody tr:last-child td { border-bottom: 0; }

        .item-name {
            color: #282b4d;
            font-weight: 700;
        }

        .tag {
            display: inline-block;
            padding: 5px 9px;
            border-radius: 7px;
            background: #f0edff;
            color: #765cf0;
            font-size: 10px;
            font-weight: 700;
        }

        .tag-found { background: #e5faf3; color: #159c77; }
        .tag-lost { background: #fff0e5; color: #d97d32; }

        .score {
            color: #179c77;
            font-weight: 800;
            white-space: nowrap;
        }

        .notice {
            padding: 12px 15px;
            margin-bottom: 18px;
            border-radius: 11px;
            background: #e8faf3;
            color: #147c60;
            font-size: 12px;
        }

        .notice.error {
            background: #fff0ef;
            color: #b84141;
        }

        .footer {
            text-align: center;
            color: #a0a3ba;
            font-size: 10px;
            padding: 30px 0 5px;
            line-height: 1.8;
        }

        .footer strong { color: #777b9a; }

        @media (max-width: 1100px) {
            .sidebar { width: 205px; }
            .main { padding: 25px 22px; }
            .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }

        @media (max-width: 760px) {
            .sidebar { display: none; }
            .main { padding: 20px 14px; }
            .chart-grid, .form-grid { grid-template-columns: 1fr; }
            .topbar { align-items: flex-start; }
            .live-pill { font-size: 10px; }
            .hero { padding: 23px; }
            .stat-card { padding: 16px; }
            .stat-number { font-size: 25px; }
        }

        @media (max-width: 400px) {
            .stats { grid-template-columns: 1fr 1fr; gap: 10px; }
            .stat-label { font-size: 10px; }
            .stat-icon { width: 32px; height: 32px; }
        }
    </style>
</head>

<body>
<div class="layout">

    <aside class="sidebar">
        <div class="brand">
            <div class="brand-icon">✦</div>
            Find<span>ly</span>
        </div>

        <div class="nav-label">WORKSPACE</div>
        <a class="nav-item active" href="#dashboard">
            <span class="nav-icon">▦</span> Dashboard
        </a>
        <a class="nav-item" href="#report-item">
            <span class="nav-icon">＋</span> Report an Item
        </a>
        <a class="nav-item" href="#analytics">
            <span class="nav-icon">◒</span> Trend Analytics
        </a>
        <a class="nav-item" href="#matches">
            <span class="nav-icon">⟷</span> Potential Matches
        </a>
        <a class="nav-item" href="#recent">
            <span class="nav-icon">◷</span> Recent Reports
        </a>

        <div class="sidebar-note">
            <strong>💜 Small things matter</strong>
            <p>Help lost belongings find their way home. Every report makes a difference.</p>
        </div>
    </aside>

    <main class="main" id="dashboard">

        <header class="topbar">
            <div>
                <div class="eyebrow">LOST & FOUND INTELLIGENCE</div>
                <h1>Your community dashboard ✨</h1>
                <div class="subtitle">
                    Track reports, explore trends, and discover possible item matches.
                </div>
            </div>
            <div class="live-pill">
                <span class="live-dot"></span> Dashboard overview
            </div>
        </header>

        {% for message in messages %}
            <div class="notice {{ message[1] }}">{{ message[0] }}</div>
        {% endfor %}

        <section class="hero">
            <h2>Lost something? Let's find it. 💫</h2>
            <p>
                A simple, data-driven platform for reporting lost and found belongings.
                Submit an item, explore report trends, and check potential matches
                based on category, description, and location.
            </p>
            <a class="hero-link" href="#report-item">＋ Submit a report</a>
        </section>

        <section class="stats">
            <div class="stat-card">
                <div class="stat-top">
                    <span class="stat-label">Lost Reports</span>
                    <span class="stat-icon orange-bg">🔎</span>
                </div>
                <div class="stat-number">{{ lost_count }}</div>
                <div class="stat-foot">Items reported as missing</div>
            </div>

            <div class="stat-card">
                <div class="stat-top">
                    <span class="stat-label">Found Reports</span>
                    <span class="stat-icon green-bg">🎒</span>
                </div>
                <div class="stat-number">{{ found_count }}</div>
                <div class="stat-foot">Items reported as found</div>
            </div>

            <div class="stat-card">
                <div class="stat-top">
                    <span class="stat-label">Potential Matches</span>
                    <span class="stat-icon purple-bg">🤝</span>
                </div>
                <div class="stat-number">{{ match_count }}</div>
                <div class="stat-foot">Possible lost-and-found pairs</div>
            </div>

            <div class="stat-card">
                <div class="stat-top">
                    <span class="stat-label">Total Reports</span>
                    <span class="stat-icon blue-bg">📈</span>
                </div>
                <div class="stat-number">{{ total_count }}</div>
                <div class="stat-foot">Lost and found combined</div>
            </div>
        </section>

        <div class="section-head" id="report-item">
            <div>
                <h2>Report an item</h2>
                <p>Share a few details to add an item to the database.</p>
            </div>
        </div>

        <section class="form-grid">
            <div class="panel form-panel">
                <div class="form-title">
                    <span class="stat-icon orange-bg">🔎</span>
                    <div>
                        <h3>I've lost something</h3>
                        <p>Tell us what you can't find.</p>
                    </div>
                </div>

                <form action="/report" method="POST">
                    <input type="hidden" name="report_type" value="Lost">

                    <label>Item name</label>
                    <input name="item_name" placeholder="e.g. Blue backpack" maxlength="100" required>

                    <label>Category</label>
                    <select name="category" required>
                        <option value="">Choose a category</option>
                        <option>Bag</option>
                        <option>Electronics</option>
                        <option>Books</option>
                        <option>Clothing</option>
                        <option>Accessories</option>
                        <option>Documents</option>
                        <option>Keys</option>
                        <option>Water Bottle</option>
                        <option>Other</option>
                    </select>

                    <label>Description</label>
                    <textarea name="description" placeholder="Color, brand, unique details..." maxlength="1000" required></textarea>

                    <label>Last seen location</label>
                    <input name="location" placeholder="e.g. College library" maxlength="150" required>

                    <button class="submit-btn" type="submit">Submit lost report →</button>
                </form>
            </div>

            <div class="panel form-panel">
                <div class="form-title">
                    <span class="stat-icon green-bg">🎒</span>
                    <div>
                        <h3>I've found something</h3>
                        <p>Help someone get their item back.</p>
                    </div>
                </div>

                <form action="/report" method="POST">
                    <input type="hidden" name="report_type" value="Found">

                    <label>Item name</label>
                    <input name="item_name" placeholder="e.g. Blue backpack" maxlength="100" required>

                    <label>Category</label>
                    <select name="category" required>
                        <option value="">Choose a category</option>
                        <option>Bag</option>
                        <option>Electronics</option>
                        <option>Books</option>
                        <option>Clothing</option>
                        <option>Accessories</option>
                        <option>Documents</option>
                        <option>Keys</option>
                        <option>Water Bottle</option>
                        <option>Other</option>
                    </select>

                    <label>Description</label>
                    <textarea name="description" placeholder="Color, brand, unique details..." maxlength="1000" required></textarea>

                    <label>Found at location</label>
                    <input name="location" placeholder="e.g. College library" maxlength="150" required>

                    <button class="submit-btn submit-found" type="submit">Submit found report →</button>
                </form>
            </div>
        </section>

        <div class="section-head" id="analytics">
            <div>
                <h2>Visual analytics 📊</h2>
                <p>Interactive charts generated from reports stored in MongoDB.</p>
            </div>
        </div>

        <section class="chart-grid">
            <div class="panel">
                <h3>Reports by category</h3>
                <div class="panel-subtitle">Which types of belongings appear most often?</div>
                <div class="chart">{{ category_chart | safe }}</div>
            </div>

            <div class="panel">
                <h3>Lost vs. found</h3>
                <div class="panel-subtitle">Compare the number of reports submitted.</div>
                <div class="chart">{{ status_chart | safe }}</div>
            </div>

            <div class="panel">
                <h3>Reports by location</h3>
                <div class="panel-subtitle">See where reports are being made.</div>
                <div class="chart">{{ location_chart | safe }}</div>
            </div>

            <div class="panel">
                <h3>Reporting activity</h3>
                <div class="panel-subtitle">Explore reports recorded over time.</div>
                <div class="chart">{{ trend_chart | safe }}</div>
            </div>
        </section>

        <div class="section-head" id="matches">
            <div>
                <h2>Potential matches 🤝</h2>
                <p>Similar reports that may refer to the same belonging.</p>
            </div>
        </div>

        <section class="panel">
            {% if matches %}
            <div class="table-wrap">
                <table>
                    <thead>
                        <tr>
                            <th>Item</th>
                            <th>Category</th>
                            <th>Location</th>
                            <th>Similarity</th>
                        </tr>
                    </thead>
                    <tbody>
                    {% for item in matches %}
                        <tr>
                            <td class="item-name">{{ item.item_name }}</td>
                            <td><span class="tag">{{ item.category }}</span></td>
                            <td>{{ item.location }}</td>
                            <td class="score">{{ item.similarity }}%</td>
                        </tr>
                    {% endfor %}
                    </tbody>
                </table>
            </div>
            {% else %}
                <div class="empty-chart">
                    <span>🧩</span>
                    <p>No potential matches yet. Add matching lost and found reports to get started.</p>
                </div>
            {% endif %}
            <p class="panel-subtitle">
                Similarity is a basic text-and-location estimate, not proof of ownership.
                Verify an item before returning it.
            </p>
        </section>

        <div class="section-head" id="recent">
            <div>
                <h2>Recent reports 🗂️</h2>
                <p>The latest lost and found submissions.</p>
            </div>
        </div>

        <section class="panel">
            {% if recent_reports %}
            <div class="table-wrap">
                <table>
                    <thead>
                        <tr>
                            <th>Item</th>
                            <th>Type</th>
                            <th>Category</th>
                            <th>Location</th>
                            <th>Reported on</th>
                        </tr>
                    </thead>
                    <tbody>
                    {% for item in recent_reports %}
                        <tr>
                            <td class="item-name">{{ item.item_name }}</td>
                            <td>
                                {% if item.report_type == "Lost" %}
                                    <span class="tag tag-lost">Lost</span>
                                {% else %}
                                    <span class="tag tag-found">Found</span>
                                {% endif %}
                            </td>
                            <td>{{ item.category }}</td>
                            <td>{{ item.location }}</td>
                            <td>{{ item.date_text }}</td>
                        </tr>
                    {% endfor %}
                    </tbody>
                </table>
            </div>
            {% else %}
                <div class="empty-chart">
                    <span>📭</span>
                    <p>No reports yet. Submit your first report above.</p>
                </div>
            {% endif %}
        </section>

        <footer class="footer">
            <strong>Findly</strong> · Lost & Found Trend Analysis and Item Matching System<br>
            Student Project · Flask · MongoDB Atlas · Python · Plotly
        </footer>
    </main>
</div>
</body>
</html>
"""


# -------------------- DASHBOARD ROUTE --------------------

@app.route("/")
def home():
    messages = []

    if lost_collection is None:
        messages.append((
            "MongoDB is not connected. Check your MONGO_URI in the .env file and restart the app.",
            "error"
        ))

        return render_template_string(
            PAGE,
            messages=messages,
            lost_count=0,
            found_count=0,
            match_count=0,
            total_count=0,
            category_chart=empty_chart("Connect MongoDB and add reports to see analytics."),
            status_chart=empty_chart("No data available yet."),
            location_chart=empty_chart("No data available yet."),
            trend_chart=empty_chart("No data available yet."),
            matches=[],
            recent_reports=[]
        )

    try:
        lost_count = safe_count(lost_collection)
        found_count = safe_count(found_collection)
        match_count = safe_count(matches_collection)
        total_count = lost_count + found_count

        lost_items = list(
            lost_collection.find().sort("_id", -1).limit(200)
        )
        found_items = list(
            found_collection.find().sort("_id", -1).limit(200)
        )

        # Prepare data for charts.
        report_data = []

        for item in lost_items:
            report_data.append({
                "Category": item.get("category", "Other"),
                "Location": item.get("location", "Unknown"),
                "Date": item.get("created_at"),
                "Type": "Lost"
            })

        for item in found_items:
            report_data.append({
                "Category": item.get("category", "Other"),
                "Location": item.get("location", "Unknown"),
                "Date": item.get("created_at"),
                "Type": "Found"
            })

        df = pd.DataFrame(report_data)

        if not df.empty:
            # 1. Reports by category.
            category_df = (
                df.groupby("Category")
                .size()
                .reset_index(name="Reports")
                .sort_values("Reports", ascending=True)
            )

            category_fig = px.bar(
                category_df,
                x="Reports",
                y="Category",
                orientation="h",
                text="Reports",
                color="Reports",
                color_continuous_scale=["#c4b5fd", "#7357f5"],
                labels={"Reports": "Number of reports", "Category": ""}
            )
            category_fig.update_traces(textposition="outside", cliponaxis=False)
            category_fig.update_layout(
                height=300,
                margin=dict(l=10, r=20, t=15, b=35),
                showlegend=False,
                coloraxis_showscale=False,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(family="DM Sans, sans-serif", color="#777b99"),
                xaxis=dict(showgrid=True, gridcolor="#f0f0f7", zeroline=False),
                yaxis=dict(showgrid=False)
            )
            category_chart = make_chart(category_fig, include_js=True)

            # 2. Lost vs found.
            status_df = (
                df.groupby("Type")
                .size()
                .reindex(["Lost", "Found"], fill_value=0)
                .rename("Reports")
                .reset_index()
            )

            status_fig = px.pie(
                status_df,
                names="Type",
                values="Reports",
                hole=0.68,
                color="Type",
                color_discrete_map={"Lost": "#ffad62", "Found": "#19b88a"}
            )
            status_fig.update_traces(
                textinfo="label+percent",
                textposition="outside",
                marker=dict(line=dict(color="#ffffff", width=4))
            )
            status_fig.update_layout(
                height=300,
                margin=dict(l=15, r=15, t=15, b=15),
                showlegend=False,
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(family="DM Sans, sans-serif", color="#777b99")
            )
            status_chart = make_chart(status_fig)

            # 3. Reports by location.
            location_df = (
                df.groupby("Location")
                .size()
                .reset_index(name="Reports")
                .sort_values("Reports", ascending=True)
                .tail(8)
            )

            location_fig = px.bar(
                location_df,
                x="Location",
                y="Reports",
                text="Reports",
                color_discrete_sequence=["#4b9cf5"]
            )
            location_fig.update_traces(
                textposition="outside",
                marker_line_width=0,
                cliponaxis=False
            )
            location_fig.update_layout(
                height=300,
                margin=dict(l=10, r=20, t=15, b=65),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(family="DM Sans, sans-serif", color="#777b99"),
                xaxis=dict(showgrid=False, tickangle=-25),
                yaxis=dict(showgrid=True, gridcolor="#f0f0f7", zeroline=False)
            )
            location_chart = make_chart(location_fig)

            # 4. Reports over time.
            df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
            trend_df = (
                df.dropna(subset=["Date"])
                .assign(Date=lambda data: data["Date"].dt.date)
                .groupby("Date")
                .size()
                .reset_index(name="Reports")
                .sort_values("Date")
            )

            if not trend_df.empty:
                trend_fig = px.line(
                    trend_df,
                    x="Date",
                    y="Reports",
                    markers=True,
                    color_discrete_sequence=["#7357f5"]
                )
                trend_fig.update_traces(
                    line=dict(width=3),
                    marker=dict(size=8, color="#7357f5")
                )
                trend_fig.update_layout(
                    height=300,
                    margin=dict(l=10, r=15, t=15, b=40),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(family="DM Sans, sans-serif", color="#777b99"),
                    xaxis=dict(showgrid=False, title="Date"),
                    yaxis=dict(showgrid=True, gridcolor="#f0f0f7", title="Reports")
                )
                trend_chart = make_chart(trend_fig)
            else:
                trend_chart = empty_chart("Date information will appear here when available.")
        else:
            category_chart = empty_chart("Submit reports to see category trends.")
            status_chart = empty_chart("Lost and found comparisons will appear here.")
            location_chart = empty_chart("Submit reports to see popular locations.")
            trend_chart = empty_chart("Report activity will appear here.")

        # Get recent potential matches.
        match_docs = list(
            matches_collection.find().sort("_id", -1).limit(10)
        )

        matches = []
        for item in match_docs:
            matches.append({
                "item_name": item.get("item_name", "Unknown item"),
                "category": item.get("category", "Other"),
                "location": item.get("location", "Unknown"),
                "similarity": item.get("similarity", 0)
            })

        # Combine lost and found reports for the recent reports table.
        recent_reports = []

        for item in lost_items:
            recent_reports.append({
                "item_name": item.get("item_name", "Unknown item"),
                "report_type": "Lost",
                "category": item.get("category", "Other"),
                "location": item.get("location", "Unknown"),
                "created_at": item.get("created_at")
            })

        for item in found_items:
            recent_reports.append({
                "item_name": item.get("item_name", "Unknown item"),
                "report_type": "Found",
                "category": item.get("category", "Other"),
                "location": item.get("location", "Unknown"),
                "created_at": item.get("created_at")
            })

        recent_reports.sort(
            key=lambda item: item.get("created_at") or datetime.min,
            reverse=True
        )

        for item in recent_reports:
            item["date_text"] = format_date(item.get("created_at"))

        return render_template_string(
            PAGE,
            messages=messages,
            lost_count=lost_count,
            found_count=found_count,
            match_count=match_count,
            total_count=total_count,
            category_chart=category_chart,
            status_chart=status_chart,
            location_chart=location_chart,
            trend_chart=trend_chart,
            matches=matches,
            recent_reports=recent_reports[:10]
        )

    except Exception as error:
        print("Dashboard error:", error)
        messages.append((
            "Something went wrong while loading dashboard data. Check the VS Code terminal.",
            "error"
        ))

        return render_template_string(
            PAGE,
            messages=messages,
            lost_count=0,
            found_count=0,
            match_count=0,
            total_count=0,
            category_chart=empty_chart("Analytics temporarily unavailable."),
            status_chart=empty_chart("Analytics temporarily unavailable."),
            location_chart=empty_chart("Analytics temporarily unavailable."),
            trend_chart=empty_chart("Analytics temporarily unavailable."),
            matches=[],
            recent_reports=[]
        )


# -------------------- REPORT SUBMISSION --------------------

@app.route("/report", methods=["POST"])
def report():
    if lost_collection is None:
        flash("MongoDB is not connected. Please check your .env file.", "error")
        return redirect("/")

    report_type = request.form.get("report_type", "").strip()
    item_name = request.form.get("item_name", "").strip()
    category = request.form.get("category", "").strip()
    description = request.form.get("description", "").strip()
    location = request.form.get("location", "").strip()

    if (
        report_type not in ["Lost", "Found"]
        or not item_name
        or not category
        or not description
        or not location
    ):
        flash("Please fill in all fields correctly.", "error")
        return redirect("/")

    report_data = {
        "item_name": item_name[:100],
        "category": category[:60],
        "description": description[:1000],
        "location": location[:150],
        "created_at": datetime.now()
    }

    try:
        if report_type == "Lost":
            result = lost_collection.insert_one(report_data)
            report_data["_id"] = result.inserted_id
            find_matches(report_data, found_collection, "Lost")
        else:
            result = found_collection.insert_one(report_data)
            report_data["_id"] = result.inserted_id
            find_matches(report_data, lost_collection, "Found")

        flash(
            f"{report_type} report submitted successfully!",
            "success"
        )

    except PyMongoError as error:
        print("Report submission error:", error)
        flash("Could not save the report. Check your MongoDB connection.", "error")

    except Exception as error:
        print("Matching error:", error)
        flash(
            "Your report may have been saved, but matching encountered an error. Check the terminal.",
            "error"
        )

    return redirect("/")




if __name__ == "__main__":
    app.run(debug=True, port=5000)
