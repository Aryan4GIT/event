"""Make the blog list match the pages in blog/.

Whoever writes a post only has to put its .html file in blog/, and its photo
there too if that is easier. This does the rest, and GitHub runs it on every
upload (.github/workflows/update-blog-list.yml):

  * file names become lowercase-with-hyphens, so links to them work
  * a photo dropped in blog/ moves to images/blog/, where the pages look for it
  * each page is listed in blog-data.js and blog.html, newest first; a page
    that has been deleted drops off the list

Title, date, summary and photo are read from the page itself. Posts carried
over from the old site have their full text in blog-data.js ("b") and are
left as they are.

    python tools/update-blog-list.py
"""
import datetime
import html
import json
import os
import re
import sys
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOG = os.path.join(ROOT, "blog")
PHOTOS = os.path.join(ROOT, "images", "blog")
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")
SUMMARY = 217          # characters, the length the older posts were cut to


def read(path):
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def warn(msg):
    # shows as a yellow note on the run's page on GitHub
    print(("::warning::" if os.environ.get("GITHUB_ACTIONS") else "warning: ") + msg)


class Post(HTMLParser):
    """The heading, date, first paragraph and first photo of an article."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.got = {}
        self.date = self.photo = None
        self.robots = ""
        self.inside = False
        self.into = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and (a.get("name") or "").lower() == "robots":
            self.robots = a.get("content") or ""
        if tag == "article":
            self.inside = True
        if tag == "title" and "title" not in self.got:
            self.into = "title"
        elif self.inside and tag == "h1" and "h1" not in self.got:
            self.into = "h1"
        elif self.inside and tag == "p" and "p" not in self.got and "crumb" not in (a.get("class") or ""):
            self.into = "p"
        elif self.inside and tag == "time" and not self.date:
            self.date = a.get("datetime")
        elif self.inside and tag == "img" and not self.photo:
            self.photo = a.get("src")
        if self.into:
            self.got.setdefault(self.into, "")

    def handle_endtag(self, tag):
        if tag == self.into:
            if not self.got[tag].strip():
                del self.got[tag]          # an empty <p></p> is not the summary
            self.into = None
        if tag == "article":
            self.inside = False

    def handle_data(self, data):
        if self.into:
            self.got[self.into] += data


def tidy(s):
    return re.sub(r"\s+", " ", s or "").strip()


def clean_name(name):
    stem = re.sub(r"[^a-z0-9]+", "-", os.path.splitext(name)[0].lower()).strip("-")
    return stem + ".html" if stem else name


def tidy_files():
    for name in sorted(os.listdir(BLOG)):
        path = os.path.join(BLOG, name)
        if not os.path.isfile(path) or not name.lower().endswith((".html", ".htm")):
            continue
        new = clean_name(name)
        if new != name:
            # same name in other letters means a newer copy of the same post
            os.replace(path, os.path.join(BLOG, new))
            print("renamed blog/%s -> blog/%s" % (name, new))

    wanted, beside = {}, set()
    for name in os.listdir(BLOG):
        if name.endswith(".html"):
            page = read(os.path.join(BLOG, name))
            for p in re.findall(r"images/blog/([^\"'?#)\s>]+)", page):
                wanted[p.lower()] = p
            beside.update(re.findall(r"src=[\"'](?:\./)?([^\"'/]+)[\"']", page))
    for name in sorted(os.listdir(BLOG)):
        # a page may point at a photo right beside it; that one has to stay
        if name.lower().endswith(PHOTO_EXT) and name not in beside:
            target = wanted.get(name.lower())
            if not target:
                warn("blog/%s: no blog page uses a photo with this name, so it was left where it is" % name)
                continue
            os.makedirs(PHOTOS, exist_ok=True)
            os.replace(os.path.join(BLOG, name), os.path.join(PHOTOS, target))
            print("moved blog/%s -> images/blog/%s" % (name, target))


def describe(slug, old):
    p = Post()
    p.feed(read(os.path.join(BLOG, slug + ".html")))
    p.close()
    if "noindex" in p.robots.lower():
        return None
    title = tidy(p.got.get("h1")) or re.sub(r"\s+[—|]\s+SHOWMAQERS$", "", tidy(p.got.get("title")))
    if not title:
        warn("blog/%s.html has no heading, so it is not on the blog page" % slug)
        return None
    try:
        day = datetime.date.fromisoformat((p.date or "").strip()[:10])
    except ValueError:
        day = datetime.date.fromisoformat(old["d"]) if old else datetime.date.today()
        warn("blog/%s.html has no readable date, so %s is used" % (slug, day))
    post = {"s": slug, "t": title, "d": day.isoformat(),
            "w": "%s %d, %d" % (day.strftime("%B"), day.day, day.year),
            "x": tidy(p.got.get("p"))[:SUMMARY].strip()}
    src = (p.photo or "").strip()
    if src and not re.match(r"(https?:)?//|data:", src):
        src = os.path.normpath(os.path.join("blog", src)).replace("\\", "/")
        if not os.path.exists(os.path.join(ROOT, src)):
            warn("blog/%s.html: its photo is missing. Upload it as %s" % (slug, src))
    if src:
        post["i"] = [src]
    return post


def card(p, sizes):
    e = lambda s: html.escape(str(s or ""), quote=True)
    img = ('<img %ssrc="%s" alt="" loading="lazy">' % (sizes.get(p["i"][0], ""), e(p["i"][0]))) if p.get("i") else ""
    return """
    <a class="post-card" href="blog/%s.html">
      %s
      <div class="pc-body">
        <time datetime="%s">%s</time>
        <h2>%s</h2>
        <p>%s</p>
        <span class="more">Read &rarr;</span>
      </div>
    </a>""" % (e(p["s"]), img, e(p["d"]), e(p["w"]), e(p["t"]), e(p["x"]))


def main():
    tidy_files()

    data_path = os.path.join(ROOT, "blog-data.js")
    src = read(data_path)
    head, body = src.split("window.POSTS = ", 1)
    old = {p["s"]: p for p in json.loads(body.strip().rstrip(";"))}
    order = {s: n for n, s in enumerate(old)}

    posts = []
    for name in sorted(os.listdir(BLOG)):
        if not name.endswith(".html"):
            continue
        slug = name[:-5]
        was = old.get(slug)
        post = was if was and "b" in was else describe(slug, was)
        if post:
            posts.append(post)
    if not posts:
        sys.exit("no blog posts found in blog/ - leaving the list alone")
    posts.sort(key=lambda p: order.get(p["s"], -1))
    posts.sort(key=lambda p: p["d"], reverse=True)      # stable: ties keep their order

    write(data_path, head + "window.POSTS = " + json.dumps(posts, ensure_ascii=False, indent=1) + ";\n")

    # the same cards in the page itself, for search engines that run no script
    page_path = os.path.join(ROOT, "blog.html")
    page = read(page_path)
    sizes = {s: wh for wh, s in re.findall(r'<img (width="\d+" height="\d+" )src="(images/blog/[^"]+)"', page)}
    cards = "".join(card(p, sizes) for p in posts)
    new, n = re.subn(r"<!--pre-->.*?<!--/pre-->", lambda m: "<!--pre-->" + cards + "<!--/pre-->", page, flags=re.S)
    if n == 1:
        write(page_path, new)
    else:
        warn("blog.html has lost its <!--pre--> markers; the list still works, from blog-data.js")
    print("%d posts listed, %d new" % (len(posts), len([p for p in posts if p["s"] not in old])))


if __name__ == "__main__":
    main()
