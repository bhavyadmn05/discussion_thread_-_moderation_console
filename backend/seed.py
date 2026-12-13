"""Fill the database with a sample discussion so the app isn't empty on first run.

    python seed.py            # adds the sample to the "general" thread
    python seed.py --thread demo

It refuses to touch a thread that already has comments. The sample shows every
state the UI handles: replies nested five deep, a reply list long enough for
"Load more replies", a removed comment whose replies stay, a comment held for
review by the AI check, and an open user report in the review queue.

Sample comments are marked as already checked, so starting the app doesn't
send them to Gemini.
"""

import argparse

from app import store
from app.config import Settings
from app.db import connect

CLIENT = "seed-script-client"

# (key, parent key, author, body)
SAMPLE = [
    ("q", None, "Meera", "Should the city library stay open until 10pm on weekends? The study rooms are full by noon every Saturday."),
    ("q1", "q", "Daniel", "Yes. Half my class studies there and the cafes near campus close at 8."),
    ("q1a", "q1", "Priya", "Late hours need staff though. Who pays for the extra shifts?"),
    ("q1b", "q1a", "Daniel", "The council approved a budget review this year. This seems like the right time to ask."),
    ("q1c", "q1b", "Priya", "Fair point. A three-month trial would tell us whether people actually come."),
    ("q1d", "q1c", "Meera", "A trial is a good compromise. I'll bring it up at the next residents' meeting."),
    ("q2", "q", "Tom", "I'd rather see longer hours on weekdays. Weekends are already busy enough."),
    ("q3", "q", "Aisha", "Could they open just the study rooms late and close the rest of the building?"),
    ("q4", "q", "Ravi", "My neighbourhood branch closes at 5 on Saturdays. Any change would help."),
    ("q5", "q", "Lena", "Please keep the children's section hours in mind too."),
    ("q6", "q", "Omar", "Self-service checkout would make late hours cheaper to run."),
    ("r", None, "Sam", "The new bus timetable for route 12 is out. Has anyone tried it yet?"),
    ("r1", "r", "Kiran", "Rode it this morning. The 8:15 is now 8:05, which suits me better."),
    ("r2", "r", "Jo", "Mine went the other way. The last bus home is now 10:40 instead of 11:10."),
    ("bad", None, "promo-deals", "Cheap followers and likes!!! Best prices, visit the links in my profile."),
    ("bad1", "bad", "Kiran", "This looks like spam. Reported."),
    ("held", None, "anon", "Anyone who disagrees with me here is an idiot and should leave."),
    ("p", None, "Grace", "Does anyone know if the farmers market moves indoors in winter?"),
    ("p1", "p", "Ben", "It moves to the community hall from November. Same hours."),
    ("rep", None, "Victor", "Totally unbiased review: my cousin's bakery is the only good one in town."),
]
for n in range(1, 11):
    SAMPLE.append((f"t{n}", None, "Resident", f"Weekend volunteer meetup, week {n}: who's coming?"))


def seed(db_path: str, thread_id: str) -> int:
    conn = connect(db_path)
    if conn.execute("SELECT 1 FROM comments WHERE thread_id = ? LIMIT 1", (thread_id,)).fetchone():
        raise SystemExit(f'Thread "{thread_id}" already has comments; nothing added.')

    ids = {}
    for key, parent, author, body in SAMPLE:
        row, _ = store.create_comment(conn, thread_id, ids.get(parent), CLIENT, author, body)
        ids[key] = row["id"]
        store.apply_ai_result(conn, row["id"], store.AIResult(0.0, [], "sample data", "seed"), 1.0, 0)

    # A comment the AI check flagged: hidden for review, in the queue.
    store.apply_ai_result(
        conn,
        ids["held"],
        store.AIResult(0.9, ["harassment"], "Insults people who disagree.", "seed"),
        threshold=0.7,
        attempts=1,
    )
    # A removed comment. Its reply stays under the [removed] placeholder.
    store.moderate(conn, ids["bad"], "remove")
    # An open user report.
    store.add_report(conn, ids["rep"], "seed-reporter-client", "Looks like an advert for a relative's business.")

    conn.close()
    return len(SAMPLE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--thread", default="general", help='thread to fill (default "general")')
    args = parser.parse_args()
    count = seed(Settings().db_path, args.thread)
    print(f'Added {count} sample comments to thread "{args.thread}".')
