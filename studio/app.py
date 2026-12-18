import copy
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import psutil

from .export import trim
from .generation import THEMES, Worker, concepts
from .store import Library
from .views import ProjectViews

NAV = (
    ("Dashboard","dashboard"), ("Create Book","create"), ("My Projects","projects"),
    ("Illustration Studio","illustrations"), ("Cover Designer","covers"),
    ("Book Editor","editor"), ("Quality Review","review"), ("Publishing Assistant","publishing"),
    ("Royalty Calculator","calculator"), ("Generation Queue","queue"), ("Settings","settings"),
    ("Logs","logs"),
)


class Studio(ProjectViews):
    def __init__(self, root, folder):
        self.root = root
        self.db = Library(folder)
        self.worker = Worker(self.db)
        self.book_id = None
        self.current = "dashboard"
        self.collapsed = False
        self.undo = {}
        self.redo = {}
        self.tasks = []
        self.messages = []
        self.refresh = None
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        root.title("ColorBook Studio")
        root.geometry("1180x760")
        root.minsize(850, 600)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-n>", lambda _: self.show("create"))
        root.bind("<Control-z>", lambda _: self.safe(lambda: self.history(False)))
        root.bind("<Control-y>", lambda _: self.safe(lambda: self.history(True)))
        self.show()
        root.after(100, self.drain)

    def close(self):
        self.worker.stop.set()
        self.worker.wake.set()
        self.root.destroy()

    def safe(self, fn):
        try:
            return fn()
        except Exception as error:
            self.messages.append(str(error))
            messagebox.showerror("ColorBook Studio", str(error), parent=self.root)

    def background(self, fn, success):
        def run():
            try:
                result = fn()
            except Exception as error:
                self.tasks.append(lambda error=error: self.report(error))
            else:
                self.tasks.append(lambda: success(result))
        threading.Thread(target=run, daemon=True).start()

    def report(self, error):
        raise RuntimeError(str(error)) from error

    def drain(self):
        while self.tasks:
            self.safe(self.tasks.pop(0))
        self.root.after(100, self.drain)

    def theme(self):
        dark = self.db.setting("theme","Dark") == "Dark"
        self.bg, self.panel, self.ink, self.muted = (
            ("#181b24","#222633","#f0f2fa","#aeb8cc") if dark else
            ("#f6f7fb","#ffffff","#21263a","#525d73"))
        accent = self.db.setting("accent","#6759cb")
        self.style.configure(".", background=self.bg, foreground=self.ink,
                             fieldbackground=self.panel, font=("Segoe UI",10))
        self.style.configure("Side.TFrame", background=self.panel)
        self.style.configure("Title.TLabel", font=("Segoe UI Semibold",26))
        self.style.configure("Muted.TLabel", foreground=self.muted)
        edge = "#373e51" if dark else "#d9ddec"
        self.style.configure("TButton", padding=(12,8), bordercolor=edge,
                             lightcolor=self.bg, darkcolor=self.bg, focuscolor=accent)
        self.style.configure("Nav.TButton", anchor="w", padding=(15,8), background=self.panel,
                             bordercolor=self.panel, lightcolor=self.panel, darkcolor=self.panel)
        self.style.configure("Selected.Nav.TButton", background=accent, foreground="white",
                             bordercolor=accent, lightcolor=accent, darkcolor=accent)
        self.style.map("Nav.TButton", background=[("active",self.bg)])
        self.style.map("Selected.Nav.TButton", background=[("active",accent)])
        self.style.configure("Card.TFrame", background=self.panel)
        self.style.configure("Metric.TLabel", background=self.panel, foreground=self.ink,
                             font=("Segoe UI Semibold",23))
        self.style.configure("MetricCaption.TLabel", background=self.panel, foreground=self.muted)
        self.style.configure("Treeview.Heading", background=self.panel,
                             bordercolor=edge, lightcolor=self.panel, darkcolor=self.panel, padding=(8,8))
        self.style.configure("Treeview", bordercolor=edge, lightcolor=edge, darkcolor=edge)
        self.style.configure("Accent.TButton", background=accent, foreground="white",
                             bordercolor=accent, lightcolor=accent, darkcolor=accent)
        self.style.map("TButton", background=[("active",self.panel)])
        self.style.map("Accent.TButton", background=[("active",accent)])
        self.style.configure("Treeview", rowheight=27, background=self.panel, fieldbackground=self.panel)
        self.style.map("Treeview", background=[("selected",accent)], foreground=[("selected","white")])
        self.style.map("TCombobox", fieldbackground=[("readonly",self.panel)],
                       foreground=[("readonly",self.ink)])

    def show(self, name=None):
        self.current = name or self.current
        if self.refresh:
            self.root.after_cancel(self.refresh)
            self.refresh = None
        if hasattr(self, "shell"):
            self.shell.destroy()
        self.theme()
        self.shell = ttk.Frame(self.root)
        self.shell.pack(fill="both", expand=True)
        sidebar = ttk.Frame(self.shell, padding=14, style="Side.TFrame")
        sidebar.pack(side="left", fill="y")
        self.button(sidebar, "☰" if self.collapsed else "☰  ColorBook Studio",
                    self.toggle).pack(fill="x", pady=(0,16))
        for label, key in NAV:
            caption = "".join(part[0] for part in label.split()) if self.collapsed else label
            button = ttk.Button(sidebar, text=caption, command=lambda key=key: self.safe(lambda:self.show(key)),
                                style="Selected.Nav.TButton" if key==self.current else "Nav.TButton")
            button.pack(fill="x", pady=2)
        self.body = ttk.Frame(self.shell, padding=(28,20))
        self.body.pack(side="left", fill="both", expand=True)
        title = dict((key, label) for label,key in NAV)[self.current]
        ttk.Label(self.body,text=title,style="Title.TLabel").pack(anchor="w",pady=(0,14))
        self.safe(getattr(self,self.current))

    def toggle(self):
        self.collapsed = not self.collapsed
        self.show()

    def button(self, parent, text, action, accent=False):
        return ttk.Button(parent, text=text, command=lambda:self.safe(action),
                          style="Accent.TButton" if accent else "TButton")

    def tools(self, *actions):
        bar = ttk.Frame(self.body)
        bar.pack(fill="x", pady=(0,10))
        for action in actions:
            self.button(bar,*action).pack(side="left",padx=(0,5))
        return bar

    def note(self, text):
        return ttk.Label(self.body,text=text,style="Muted.TLabel",wraplength=650,justify="left")

    def form(self, fields):
        pane = ttk.Frame(self.body)
        pane.pack(fill="x",pady=(0,10))
        controls = {}
        for index,(name, default, choices) in enumerate(fields):
            row, col = index//2, index%2*2
            ttk.Label(pane,text=name).grid(row=row,column=col,sticky="w",padx=(0,8),pady=3)
            value = tk.StringVar(self.root,value=default)
            controls[name] = value
            item = (ttk.Combobox(pane,textvariable=value,values=choices,width=17,
                                 state="readonly" if isinstance(choices,tuple) else "normal") if choices
                    else ttk.Entry(pane,textvariable=value,width=19))
            item.grid(row=row,column=col+1,sticky="ew",padx=(0,12),pady=3)
            pane.columnconfigure(col+1,weight=1)
        return lambda key: controls[key].get().strip()

    def table(self, columns, parent=None):
        tree = ttk.Treeview(parent or self.body,columns=list(columns),show="headings")
        for name,width in columns.items():
            tree.heading(name,text=name)
            tree.column(name,width=width,minwidth=35)
        tree.pack(fill="both",expand=True)
        return tree

    def book(self):
        if not self.book_id:
            raise ValueError("Open or create a project first.")
        return self.db.get(self.book_id)

    def idle(self, book):
        if any(row[1]==book["id"] and row[2] in ("queued","running") for row in self.db.jobs()):
            raise ValueError("Pause or cancel generation before editing this project.")

    def edit(self, book, action, refresh=True):
        self.idle(book)
        previous = copy.deepcopy(book)
        action(book)
        book["approved"] = False
        self.db.save(book)
        history = self.undo.setdefault(book["id"],[])
        history.append(previous)
        del history[:-30]
        self.redo[book["id"]] = []
        if refresh:
            self.show()

    def history(self, forward):
        book = self.book()
        self.idle(book)
        source,target = (self.redo,self.undo) if forward else (self.undo,self.redo)
        items = source.get(book["id"])
        if items:
            target.setdefault(book["id"],[]).append(book)
            version = items.pop()
            version["approved"] = False
            self.db.save(version)
            self.show()

    def dashboard(self):
        projects = self.db.projects()
        count = sum(bool(p.get("model_name")) for b in projects for p in b["pages"])
        jobs = sum(row[2] in ("queued","running") for row in self.db.jobs())
        free = shutil.disk_usage(self.db.root).free / 1024**3
        cards = ttk.Frame(self.body)
        cards.pack(fill="x", pady=(0,17))
        for index, (caption, value) in enumerate((
                ("Book projects", len(projects)), ("Generated illustrations", count),
                ("Active jobs", jobs), ("Free storage", f"{free:.1f} GiB"))):
            cards.columnconfigure(index, weight=1, uniform="metrics")
            card = ttk.Frame(cards, style="Card.TFrame", padding=(15,12))
            card.grid(row=0,column=index,sticky="ew",padx=(0,9) if index<3 else 0)
            ttk.Label(card,text=value,style="Metric.TLabel").pack(anchor="w")
            ttk.Label(card,text=caption,style="MetricCaption.TLabel").pack(anchor="w")
        self.tools(("Create Book",lambda:self.show("create"),True),
                   ("Generation Queue",lambda:self.show("queue")))
        telemetry = self.note("Reading system usage…")
        telemetry.pack(anchor="w", pady=(0,12))
        def sample():
            memory = psutil.virtual_memory()
            cpu = psutil.cpu_percent(interval=.25)
            result = f"CPU {cpu:.0f}%   ·   RAM {memory.percent:.0f}%  ({memory.total/1024**3:.1f} GiB)"
            detector = shutil.which("nvidia-smi")
            if not detector:
                return result
            try:
                command = [detector,"--query-gpu=name,utilization.gpu,memory.used,memory.total",
                           "--format=csv,noheader,nounits"]
                data = subprocess.run(command,capture_output=True,text=True,timeout=3,
                                      creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),check=True)
                name,utilisation,used,total = data.stdout.splitlines()[0].split(", ")
                return result + f"   ·   {name} {utilisation}%   ·   VRAM {used}/{total} MiB"
            except (subprocess.SubprocessError, OSError, ValueError, IndexError):
                return result
        def status(value):
            if telemetry.winfo_exists():
                telemetry.configure(text=value)
        self.background(sample,status)
        ttk.Label(self.body,text="Recent projects",font=("Segoe UI Semibold",13)).pack(anchor="w",pady=(10,8))
        if projects:
            self.project_table(projects[:10])
        else:
            empty = ttk.Frame(self.body,style="Card.TFrame",padding=26)
            empty.pack(fill="x")
            ttk.Label(empty,text="No projects yet",style="MetricCaption.TLabel").pack(anchor="w")
            ttk.Label(empty,text="Create a book to plan concepts or import existing artwork.",
                      style="MetricCaption.TLabel").pack(anchor="w",pady=(6,0))

    def project_table(self, books):
        tree = self.table({"Book":280,"Theme":150,"Artwork":80,"State":110})
        def open_book():
            if tree.selection():
                self.book_id = tree.selection()[0]
                self.show("editor")
        for book in books:
            tree.insert("","end",iid=book["id"],values=(
                book["title"],book["theme"],sum(bool(p.get("processed")) for p in book["pages"]),
                "Archived" if book.get("archived") else "Approved" if book.get("approved") else "In progress"))
        tree.bind("<Double-1>",lambda _:self.safe(open_book))
        tree.bind("<Return>",lambda _:self.safe(open_book))
        return tree,open_book

    def projects(self):
        bar = self.tools(("Create",lambda:self.show("create"),True),("Restore package",self.restore))
        entry = ttk.Entry(bar,width=15)
        entry.pack(side="left",padx=5)
        books = self.db.projects()
        tree, opening = self.project_table(books)
        def search():
            needle = entry.get().strip().casefold()
            for book in books:
                key = book["id"]
                if needle in (book["title"]+" "+book["theme"]).casefold():
                    tree.reattach(key,"","end")
                else:
                    tree.detach(key)
        entry.bind("<Return>",lambda _:search())
        def manage(action):
            if not tree.selection():
                return
            book = self.db.get(tree.selection()[0])
            self.idle(book)
            if action=="rename":
                title = simpledialog.askstring("Rename project","New title",initialvalue=book["title"],parent=self.root)
                if title and title.strip():
                    self.edit(book,lambda b:b.update(title=title.strip()))
            elif action=="duplicate":
                self.db.duplicate(book)
                self.show()
            elif action=="trash":
                if messagebox.askyesno("Move project to Trash",
                        f"Remove {book['title']} from the project library?", parent=self.root):
                    self.db.trash(book)
                    if self.book_id == book["id"]:
                        self.book_id = None
                    self.show()
            else:
                book["archived"] = not book.get("archived")
                self.db.save(book)
                self.show()
        for action in (("Search",search),("Open",opening),("Rename",lambda:manage("rename")),
                       ("Duplicate",lambda:manage("duplicate")),("Archive",lambda:manage("archive")),
                       ("Trash",lambda:manage("trash"))):
            self.button(bar,*action).pack(side="left",padx=2)

    def create(self):
        form = self.form([
            ("Title","",None),("Subtitle","",None),("Author","",None),("Description","",None),
            ("Theme","Cute animals",list(THEMES)),("Age range","4–8",None),
            ("Audience","Children",None),("Illustrations","30",None),
            ("Difficulty","Simple",("Simple","Moderate","Detailed")),("Style","Rounded outlines",None),
            ("Width (in)","8.5",None),("Height (in)","11",None),
            ("Bleed","No",("No","Yes")),("Printing","Single-sided",("Single-sided","Double-sided")),
            ("Paper","white",("white","cream")),("Page numbers","No",("No","Yes")),
            ("Custom instructions","",None),("Resolution","512",None),("Steps","24",None),
            ("Guidance","7",None),("Retries","1",None),("Negative prompt","",None),
            ("Sampler","DPM++",("DPM++","Model default")),("Output folder",self.db.setting("export"),None),
        ])
        def make(mode):
            if mode=="auto" and not self.db.setting("model"):
                raise ValueError("Select a local model directory in Settings first.")
            book = {"title":form("Title"),"subtitle":form("Subtitle"),"author":form("Author"),
                    "description":form("Description"),"theme":form("Theme"),"age":form("Age range"),
                    "audience":form("Audience"),"difficulty":form("Difficulty"),"style":form("Style"),
                    "trim":[float(form("Width (in)")),float(form("Height (in)"))],"paper":form("Paper"),
                    "single_sided":form("Printing")=="Single-sided","bleed":form("Bleed")=="Yes",
                    "numbers":form("Page numbers")=="Yes","instructions":form("Custom instructions"),
                    "resolution":int(form("Resolution")),"steps":int(form("Steps")),"guidance":float(form("Guidance")),
                    "retries":int(form("Retries")),"negative":form("Negative prompt"),"sampler":form("Sampler"),"output_folder":form("Output folder")}
            if not all(book[key] for key in ("title","author","theme","age")):
                raise ValueError("Enter the title, author, theme and age range.")
            trim(book)
            if not (1<=book["steps"]<=150 and 1<=book["guidance"]<=30 and 0<=book["retries"]<=3):
                raise ValueError("Use 1–150 steps, guidance from 1–30 and 0–3 retries.")
            pages = [] if mode=="import" else concepts(book,int(form("Illustrations")))
            book = self.db.create(book)
            book["pages"] = pages
            self.db.save(book)
            self.book_id = book["id"]
            if mode=="auto":
                book["automation"] = True
                self.enqueue(book,True)
            else:
                self.show("illustrations")
        self.tools(("Generate Complete Book",lambda:make("auto"),True),
                   ("Plan concepts",lambda:make("plan")),("Create for imports",lambda:make("import")))

    def enqueue(self, book, approve=False):
        self.idle(book)
        model = self.db.setting("model")
        if not model:
            raise ValueError("Select a local Diffusers model in Settings.")
        missing = [page for page in book["pages"] if page.get("prompt") and not page.get("processed")]
        if not missing:
            raise ValueError("Add at least one pending concept.")
        if not approve and any(not page.get("concept_approved") for page in missing):
            raise ValueError("Approve the pending concepts first.")
        for page in missing:
            page["concept_approved"] = True
        book.update(model=model,profile=self.db.setting("profile","Auto"),
                    model_licence=self.db.setting("licence","Unverified"),
                    cpu_threads=int(self.db.setting("cpu_threads","4")))
        self.db.save(book)
        self.db.enqueue(book)
        self.worker.wake.set()
        self.show("queue")

    def queue(self):
        bar = self.tools()
        tree = self.table({"Project":210,"State":85,"Progress":360})
        def refresh():
            selected = tree.selection()
            tree.delete(*tree.get_children())
            names = {book["id"]:book["title"] for book in self.db.projects()}
            for job,book,state,detail,_ in self.db.jobs():
                tree.insert("","end",iid=job,values=(names.get(book,book),state,detail))
            if selected and tree.exists(selected[0]):
                tree.selection_set(selected[0])
            self.refresh = self.root.after(1500,refresh)
        def change(target, allowed):
            if tree.selection():
                key = tree.selection()[0]
                for job,_,state,_,_ in self.db.jobs():
                    if job==key and state in allowed:
                        self.db.state(job,target,state)
                        self.worker.wake.set()
        for caption,target,allowed in (("Pause","paused",("queued","running")),
                                       ("Resume / retry","queued",("paused","failed")),
                                       ("Cancel","cancelled",("queued","running","paused"))):
            self.button(bar,caption,lambda t=target,a=allowed:change(t,a)).pack(side="left",padx=4)
        def priority(offset):
            if tree.selection():
                self.db.reprioritize(tree.selection()[0], offset)
        self.button(bar,"Raise priority",lambda:priority(1)).pack(side="left",padx=4)
        self.button(bar,"Lower priority",lambda:priority(-1)).pack(side="left",padx=4)
        refresh()

    def settings(self):
        items = [("Theme","theme","Dark",("Dark","Light")),("Accent","accent","#6759cb",None),
                 ("Model directory","model","",None),("Model licence","licence","Unverified",None),
                 ("Hardware profile","profile","Auto",("Auto","Low resource","Balanced","High performance","CPU")),
                 ("CPU thread limit","cpu_threads","4",None),
                 ("Export folder","export","",None)]
        form = self.form([(label,self.db.setting(key,default),items) for label,key,default,items in items])
        def save():
            self.root.winfo_rgb(form("Accent"))
            if not 1<=int(form("CPU thread limit"))<=32:
                raise ValueError("Choose a CPU thread limit from 1 to 32.")
            for label,key,_,_ in items:
                self.db.configure(key,form(label))
            self.show()
        self.tools(("Save settings",save,True))
        self.note(f"Project library  {self.db.root}\nSet COLORBOOK_LIBRARY before launch to change library.").pack(anchor="w")

    def logs(self):
        table = self.table({"Event":660})
        for entry in self.messages+[f"{state}  {detail}" for _,_,state,detail,_ in self.db.jobs()]:
            table.insert("","end",values=(entry,))
