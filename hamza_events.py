"""Events & Sales tab: upcoming commercial events and earnings report."""
from datetime import date, timedelta
from tkinter import filedialog
import customtkinter as ctk
import hamza_remotion as remo

def nth(year, month, weekday, n):
    d = date(year, month, 1)
    return d + timedelta((weekday - d.weekday()) % 7 + 7 * (n - 1))

def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    return date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)

def upcoming(today=None):
    today = today or date.today()
    found = []
    for y in (today.year, today.year + 1):
        thanks = nth(y, 11, 3, 4)
        fixed = {"New Year Sale": (1, 1), "Valentines Day Offer": (2, 14), "Womens Day": (3, 8), "St Patricks Day": (3, 17), "Spring Sale": (3, 20),
                 "Earth Day": (4, 22), "Summer Sale": (6, 21), "Back To School": (8, 1), "World Tourism Day": (9, 27), "Halloween Sale": (10, 31),
                 "Singles Day Deals": (11, 11), "Christmas Sale": (12, 25), "Year End Clearance": (12, 31)}
        events = {k: date(y, *v) for k, v in fixed.items()}
        events.update({"Easter Sale": easter(y), "Mothers Day": nth(y, 5, 6, 2), "Fathers Day": nth(y, 6, 6, 3), "Thanksgiving": thanks,
                       "Black Friday": thanks + timedelta(1), "Cyber Monday": thanks + timedelta(4)})
        found += [(d, k) for k, d in events.items() if 14 <= (d - today).days <= 150]
    return [(k, (d - today).days) for d, k in sorted(found)]

def page(app, f):
    app.var("ev_action", "Event videos"); app.var("ev_event", "All upcoming"); app.var("ev_csv", "")
    c = app.card(f, "Events & Sales"); c.pack(fill="x", pady=2)
    r = ctk.CTkFrame(c, fg_color="transparent"); r.pack(fill="x", padx=12, pady=4)
    for label, name, vals in (("Action", "ev_action", ["Event videos", "AI research", "Sales report"]), ("Event", "ev_event", ["All upcoming", *[k for k, _ in upcoming()]])):
        ctk.CTkLabel(r, text=label).pack(side="left", padx=(0, 4))
        ctk.CTkOptionMenu(r, variable=app.vars[name], values=vals, width=200).pack(side="left", padx=(0, 14))
    r = ctk.CTkFrame(c, fg_color="transparent"); r.pack(fill="x", padx=12, pady=4)
    ctk.CTkLabel(r, text="Earnings CSV (sirf Sales report)").pack(side="left", padx=(0, 6))
    ctk.CTkButton(r, text="Browse", width=80, command=lambda: app.vars["ev_csv"].set(filedialog.askopenfilename(filetypes=[("CSV", "*.csv")]))).pack(side="left")
    ctk.CTkEntry(r, textvariable=app.vars["ev_csv"], width=380).pack(side="left", padx=4)
    text = "\n".join(f"{name}:  {days} din baqi" for name, days in upcoming())
    ctk.CTkLabel(c, text=text + "\n\nRUN = ideas file banegi, phir Remotion Studio mein MAKE VIDEOS dabayein. AI research wahan wali API keys use karta hai.",
                 justify="left").pack(anchor="w", padx=12, pady=8)

def job(app):
    action, chosen = app.vars["ev_action"].get(), app.vars["ev_event"].get()
    if action == "Sales report":
        return remo.sales_report(app, app.vars["ev_csv"].get().strip())
    names = [k for k, _ in upcoming()] if chosen == "All upcoming" else [chosen]
    if action == "AI research":
        key = app.vars["rm_key"].get().strip()
        if not key: raise RuntimeError("Remotion Studio mein API key likhein.")
        rows = remo.ask_ai(key, f"For these events: {names[:6]}, suggest stock video ideas buyers need (sales, offers, celebration). Return only JSON: an object with key ideas, a list of 20 objects with keys "
                           f"prompt, title (max 30 chars), template (one of {list(remo.WORDS)}), theme (one of {remo.THEMES}), labels (2 strings: offer text, short line).")["ideas"]
    else:
        offers = ["50% OFF", "BIG SALE", "NEW OFFER", "SHOP NOW"]
        rows = [{"prompt": f"{e} {t} video", "title": e, "template": t, "theme": remo.THEMES[(i * 5 + j) % len(remo.THEMES)], "labels": [offers[(i + j) % 4], "LIMITED TIME OFFER"]}
                for i, e in enumerate(names) for j, t in enumerate(("promo", "confetti", "countdown", "lowerthird", "bubbles") if len(names) == 1 else ("promo", "confetti", "lowerthird"))]
    remo.save_ideas(app, rows, "EVENTS")
