"""
The whole path of the final presentation over real HTTP: project, proposal, chat,
offer, wallet and escrow, contract, delivery, review, admin panel. It creates real rows, so use it only on
an installation with sample data (DEMO_DATA=1).

    pip install requests
    python scripts/smoke_test.py http://localhost:8000

The last step blocks logins of one made-up address for 5 minutes, nothing else.
"""
import re
import sys
import time

import requests

BASE = sys.argv[1]
ok = True


def check(name, value):
    global ok
    ok &= bool(value)
    print("PASS" if value else "FAIL", name)


class Browser(requests.Session):
    def __init__(self, email=None, password="Demo@12345"):
        super().__init__()
        if email:
            page = self.get(BASE + "/login/").text
            name = "username" if 'name="username"' in page else "email"
            r = self.send_form("/login/", {name: email, "password": password})
            check(f"login {email}", r.ok and "/login" not in r.url)

    def send_form(self, path, data=None, files=None):
        if "csrftoken" not in self.cookies:
            self.get(BASE + "/login/")
        return self.post(
            BASE + path, data={**(data or {}), "csrfmiddlewaretoken": self.cookies["csrftoken"]},
            files=files, headers={"Referer": BASE + path},
        )


def first(pattern, text):
    found = re.search(pattern, text)
    return found.group(1) if found else None


emp = Browser("ali.rezaei@example.com")
free = Browser("sara.karimi@example.com")
other = Browser("negar.hosseini@example.com")

form = emp.get(BASE + "/projects/new/").text
cat = first(r'name="categories" value="(\d+)"', form)
skill = first(r'name="skills" value="(\d+)"', form)
title = f"سناریوی ارائه {int(time.time())}"
r = emp.send_form("/projects/new/", {
    "title": title, "description": "شرح پروژه", "pricing_type": "fixed", "budget": "5000000",
    "categories": cat, "skills": skill, "action": "publish",
})
pid = first(r"/projects/(\d+)/$", r.url)
check("employer publishes a project", pid and title in r.text)
check("freelancer finds it", title in free.get(BASE + "/projects/", params={"q": title}).text)

proposal = {"amount": "4500000", "cover_letter": "متن پیشنهاد", "estimated_days": "12"}
r = free.send_form(f"/projects/{pid}/proposal/", proposal)
check("proposal is sent", r.ok and title in r.text)
own = emp.send_form(f"/projects/{pid}/proposal/", proposal)
check("own project is refused", "my-proposals" not in own.url)

review = emp.get(f"{BASE}/projects/{pid}/proposals/").text
prop = first(r"/proposals/(\d+)/offer/", review)
check("employer sees the proposal", prop)
r = emp.send_form(f"/proposals/{prop}/conversation/")
conv = first(r"/messages/(\d+)/", r.url)
check("conversation before hiring", conv)
free.send_form(f"/messages/{conv}/send/", {"body": "سلام، آماده‌ام."})
check("message arrives", "سلام، آماده‌ام." in emp.get(f"{BASE}/messages/{conv}/").text)
check("conversation is private", other.get(f"{BASE}/messages/{conv}/").status_code in (403, 404))

r = emp.send_form("/wallet/deposit/", {"amount": "4400000"})
check("employer charges the wallet", r.ok and "/wallet/" in r.url)
r = emp.send_form(f"/proposals/{prop}/offer/",
                  {"amount": "4400000", "duration_days": "10", "terms": "دو مرحله تحویل"})
offer = first(r"/offers/(\d+)/", r.url + r.text)
check("offer is sent", offer)
check("offer is notified", "/notifications/" in free.get(BASE + "/").text)
r = free.send_form(f"/offers/{offer}/accept/")
ws = f"/projects/{pid}/workspace/"
check("contract opens the workspace", free.get(BASE + ws).status_code == 200)
check("money is held in escrow", "در امانت" in free.get(BASE + ws).text)
check("workspace is private", other.get(BASE + ws).status_code in (403, 404))
early = emp.send_form(ws + "review/", {"rating": "5", "comment": "زود"})
check("review before completion is refused", "زود" not in emp.get(BASE + ws).text)

r = free.send_form(ws + "deliveries/new/", {"title": "نسخه‌ی اول", "description": "کار کامل"},
                   files={"file": ("result.txt", b"final result", "text/plain")})
page = emp.get(BASE + ws).text
did = first(r"/deliveries/(\d+)/", page)
check("delivery with a file", did)
got = emp.get(f"{BASE}{ws}deliveries/{did}/file/")
check("employer downloads the file", got.content == b"final result")
check("file is private", other.get(f"{BASE}{ws}deliveries/{did}/file/").status_code in (403, 404))
emp.send_form(f"{ws}deliveries/{did}/approve/")
check("freelancer is paid", "پرداخت‌شده به فریلنسر" in free.get(BASE + ws).text)
emp.send_form(ws + "review/", {"rating": "5", "comment": "همکاری عالی"})
check("review after completion", "همکاری عالی" in emp.get(BASE + ws).text)

admin = Browser("admin@marketplace.test")
check("admin panel", admin.get(BASE + "/admin/").status_code == 200)
check("admin panel is closed for others", emp.get(BASE + "/admin/").status_code == 403)
check("assistant page", emp.get(BASE + "/assistant/").status_code == 200)

guest = Browser()
codes = [guest.send_form("/login/", {"email": "x@y.zz", "username": "x@y.zz", "password": "bad"}).status_code
         for _ in range(7)]
check(f"login limit works across processes {codes}", codes[:5].count(429) == 0 and codes[5:] == [429, 429])
sys.exit(not ok)
