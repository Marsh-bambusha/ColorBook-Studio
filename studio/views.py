import copy
import json
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageOps, ImageTk

from .export import COVERS, artwork_box, cover, export, layout, trim, verify_pdf
from .generation import concepts
from .images import process, read_image
from .publishing import RULES, listing, royalty


class ProjectViews:
    def illustrations(self):
        self.pages("concepts")

    def review(self):
        self.pages("review")

    def editor(self):
        self.pages("editor")

    def pages(self, mode):
        if not self.book_id:
            self.note("Open a project to continue.").pack(anchor="w")
            self.tools(("My Projects", lambda:self.show("projects")),
                       ("Create Book", lambda:self.show("create"), True))
            return
        book = self.book()
        self.note(f"{book['title']}  ·  {len(layout(book))} interior pages").pack(anchor="w",pady=(0,9))
        bar = self.tools()
        pane = ttk.Panedwindow(self.body,orient="horizontal")
        pane.pack(fill="both",expand=True)
        left,right = ttk.Frame(pane),ttk.Frame(pane)
        pane.add(left,weight=3)
        pane.add(right,weight=4)
        table = self.table({"Page":40,"Concept":195,"Status":94},left)
        canvas = tk.Canvas(right,background=self.panel,highlightthickness=0)
        canvas.pack(fill="both",expand=True)
        mode_value = tk.StringVar(self.root,value="Processed")
        mode_switch = ttk.Combobox(right,textvariable=mode_value,state="readonly",
                                   values=("Processed","Original","Compare","Page layout","Two-page spread"))
        mode_switch.pack(fill="x",pady=5)

        def selected():
            return sorted(int(key) for key in table.selection())
        def first():
            keys = selected()
            if not keys:
                raise ValueError("Select an illustration or page.")
            return keys[0]

        def preview(event=None):
            canvas.delete("all")
            canvas.photos = []
            if not selected():
                return
            page = book["pages"][first()]
            width,height = max(80,canvas.winfo_width()),max(80,canvas.winfo_height())
            value = mode_value.get()
            if value in ("Page layout", "Two-page spread"):
                pages = layout(book)
                number = next((i for i, (_, art) in enumerate(pages, 1) if art is page), 1)
                first_page = number - number % 2
                spread = [first_page, first_page+1] if value=="Two-page spread" else [number]
                bleed = RULES["bleed"] if book["bleed"] else 0
                tw, th = book["trim"]
                tw, th = (tw+bleed)*72, (th+2*bleed)*72
                factor = min((width/len(spread)-20)/tw,(height-20)/th)
                w,h = tw*factor,th*factor
                for position,num in enumerate(spread):
                    if not 1<=num<=len(pages):
                        continue
                    x0 = width*(position+.5)/len(spread)-w/2
                    y0 = (height-h)/2
                    canvas.create_rectangle(x0,y0,x0+w,y0+h,fill="white",outline="#665d85")
                    left_bleed = bleed*72*factor if num%2==0 else 0
                    right_bleed = bleed*72*factor-left_bleed
                    v_bleed = bleed*72*factor
                    if bleed:
                        canvas.create_rectangle(x0+left_bleed,y0+v_bleed,x0+w-right_bleed,y0+h-v_bleed,
                                                outline="#b6466a",dash=(3,3))
                    gutter = next((margin for limit,margin in RULES["gutters"] if len(pages)<=limit),0.875)*72*factor
                    outside = (.375 if bleed else .25)*72*factor
                    left,right = (gutter,outside) if num%2 else (outside,gutter)
                    canvas.create_rectangle(x0+left_bleed+left,y0+v_bleed+outside,
                                            x0+w-right_bleed-right,y0+h-v_bleed-outside,
                                            outline="#6759cb",dash=(3,4))
                    kind,art = pages[num-1]
                    if kind=="art":
                        with Image.open(self.db.assets(book)/art["processed"]) as image:
                            x,y,pw,ph = artwork_box(book,len(pages),num,art,image.size)
                            image.thumbnail((max(1,int(pw*factor)), max(1,int(ph*factor))))
                            photo = ImageTk.PhotoImage(image)
                        canvas.photos.append(photo)
                        canvas.create_image(x0+x*factor,y0+h-(y+ph)*factor,anchor="nw",image=photo)
                    elif kind!="blank":
                        canvas.create_text(x0+w/2,y0+h/3,text=book["title"] if kind=="title" else kind.title(),
                                           fill="#211d2b",width=max(50,w-40))
                return
            width_limit,height_limit = width-12,height-12
            if not page.get("processed"):
                return
            keys = {"Compare":("original","processed"),"Original":("original",)}.get(value,("processed",))
            for index,key in enumerate(keys):
                with Image.open(self.db.assets(book)/page[key]) as image:
                    image.thumbnail((max(30,int(width_limit/len(keys))),max(30,int(height_limit))))
                    photo = ImageTk.PhotoImage(image)
                canvas.photos.append(photo)
                canvas.create_image(width*(index+.5)/len(keys),height/2,image=photo)

        def import_images(replace=False):
            self.idle(book)
            index = first() if replace else None
            formats = [("Images","*.png *.jpg *.jpeg *.webp *.tiff *.bmp")]
            names = (filedialog.askopenfilename(filetypes=formats),) if replace else filedialog.askopenfilenames(filetypes=formats)
            names = [name for name in names if name]
            if not names:
                return
            licence = simpledialog.askstring("Asset licence","Commercial permissions or source",
                                             initialvalue="Unverified",parent=self.root)
            if licence is None:
                return
            folder = self.db.assets(book)
            prior = [p["hash"] for i,p in enumerate(book["pages"]) if "hash" in p and i!=index]
            imported = []
            for name in names:
                result = process(read_image(name),folder,prior)
                prior.append(result["hash"])
                imported.append({**result,"concept":Path(name).stem,"licence":licence})
            def change(b):
                if replace:
                    b["pages"][index] = imported[0]
                else:
                    b["pages"].extend(imported)
            self.edit(book,change)

        def mark(value):
            indices = selected()
            key = "concept_approved" if mode=="concepts" else "approved"
            def change(b):
                for index in indices:
                    b["pages"][index][key] = value
            if indices:
                self.edit(book,change)

        def prompt():
            index = first()
            page = book["pages"][index]
            value = simpledialog.askstring("Edit prompt","Illustration prompt",
                                           initialvalue=page.get("prompt",""),parent=self.root)
            if value:
                self.edit(book,lambda b:b["pages"][index].update(
                    prompt=value,seed=page.get("seed",index+1),concept_approved=False))

        def refresh_concept():
            index = first()
            existing = {page.get("concept") for page in book["pages"]}
            next_page = next((page for page in concepts(book,200) if page["concept"] not in existing),None)
            if not next_page:
                raise ValueError("Edit the prompt or create a project with another theme.")
            if book["pages"][index].get("processed"):
                raise ValueError("Remove the linked image before changing the concept.")
            self.edit(book,lambda b:b["pages"].__setitem__(index,next_page))

        def reset_images():
            indices = [index for index in selected() if book["pages"][index].get("prompt")]
            if not indices:
                raise ValueError("Choose a page with a generation prompt.")
            def change(b):
                for index in indices:
                    page = b["pages"][index]
                    for key in ("original","processed","hash","warnings","model_name"):
                        page.pop(key,None)
                    page.update(seed=(page["seed"]+1)%2**32,approved=False,concept_approved=False)
            self.edit(book,change)

        def adjust():
            self.idle(book)
            index = first()
            page = book["pages"][index]
            if not page.get("original"):
                raise ValueError("Select an imported or generated image.")
            threshold = simpledialog.askinteger("Image cleanup","Black/white threshold",minvalue=1,maxvalue=254,
                                               initialvalue=page.get("threshold",155),parent=self.root)
            if threshold is None:
                return
            weight = simpledialog.askinteger("Line weight","-1 thinner, 0 unchanged, 1 thicker",
                                            minvalue=-1,maxvalue=1,initialvalue=page.get("thickness",0),parent=self.root)
            if weight is None:
                return
            folder = self.db.assets(book)
            original = page["original"]
            prior = [p["hash"] for i,p in enumerate(book["pages"]) if "hash" in p and i!=index]
            result = process(read_image(folder/original),folder,prior,threshold,weight,original)
            self.edit(book,lambda b:b["pages"][index].update(result))

        def arrange(source,target):
            if 0 <= target < len(book["pages"]) and target!=source:
                self.edit(book,lambda b:b["pages"].insert(target,b["pages"].pop(source)))

        def remove():
            ids = selected()
            if ids:
                self.edit(book,lambda b:[b["pages"].pop(index) for index in reversed(ids)])

        def placement():
            index = first()
            page = book["pages"][index]
            scale = simpledialog.askinteger("Page placement","Width scale (%)",minvalue=10,maxvalue=100,
                                            initialvalue=page.get("scale",100),parent=self.root)
            if scale is None:
                return
            alignment = simpledialog.askstring("Page placement","Left, Centre or Right",
                initialvalue=page.get("alignment","Centre"),parent=self.root)
            if alignment is not None:
                if alignment.title() not in ("Left","Centre","Right"):
                    raise ValueError("Choose Left, Centre or Right.")
                self.edit(book,lambda b:b["pages"][index].update(scale=scale,alignment=alignment.title()))

        def fullscreen():
            page = book["pages"][first()]
            if not page.get("processed"):
                return
            window = tk.Toplevel(self.root)
            window.title(page["concept"])
            window.geometry("960x720")
            field = tk.Canvas(window,background=self.panel)
            field.pack(fill="both",expand=True)
            with Image.open(self.db.assets(book)/page["processed"]) as file:
                image = file.copy()
            zoom = [.5]
            def draw():
                rescaled = image.resize(tuple(max(1,round(d*zoom[0])) for d in image.size))
                field.photo = ImageTk.PhotoImage(rescaled)
                field.delete("all")
                field.create_image(0,0,anchor="nw",image=field.photo)
                field.configure(scrollregion=(0,0,*rescaled.size))
            def wheel(event):
                zoom[0] = min(3,max(.1,zoom[0]*(1.15 if event.delta>0 else 1/1.15)))
                draw()
            field.bind("<MouseWheel>",wheel)
            field.bind("<ButtonPress-1>",lambda e:field.scan_mark(e.x,e.y))
            field.bind("<B1-Motion>",lambda e:field.scan_dragto(e.x,e.y,gain=1))
            window.bind("<Escape>",lambda _:window.destroy())
            draw()

        def gallery():
            window = tk.Toplevel(self.root)
            window.title("Illustration gallery")
            window.geometry("780x615")
            artwork = [(index,page) for index,page in enumerate(book["pages"]) if page.get("processed")]
            content = ttk.Frame(window,padding=12)
            content.pack(fill="both",expand=True)
            footer = ttk.Frame(window,padding=8)
            footer.pack(fill="x")
            location = [0]
            def choose(index):
                table.selection_set(str(index))
                table.see(str(index))
                window.destroy()
            def draw(offset=0):
                location[0] = max(0,min(max(0,(len(artwork)-1)//12),location[0]+offset))
                for item in content.winfo_children():
                    item.destroy()
                content.images = []
                for cell,(index,page) in enumerate(artwork[12*location[0]:12*(location[0]+1)]):
                    with Image.open(self.db.assets(book)/page["processed"]) as image:
                        image.thumbnail((138,125))
                        photo = ImageTk.PhotoImage(image)
                    content.images.append(photo)
                    caption = f"{index+1}. {page['concept'][:20]}"
                    button = ttk.Button(content,image=photo,text=caption,compound="top",
                                        command=lambda index=index:choose(index))
                    button.grid(row=cell//4,column=cell%4,padx=5,pady=5,sticky="nsew")
                    content.columnconfigure(cell%4,weight=1)
            self.button(footer,"Previous",lambda:draw(-1)).pack(side="left",padx=4)
            self.button(footer,"Next",lambda:draw(1)).pack(side="left",padx=4)
            draw()

        for index,page in enumerate(book["pages"]):
            status = ("Approved" if page.get("approved") else "Warnings" if page.get("warnings") else "For review"
                      ) if page.get("processed") else ("Withheld" if page.get("generation_error") else
                      "Approved plan" if page.get("concept_approved") else "Pending"
                      ) if page.get("prompt") else "Blank"
            table.insert("","end",iid=str(index),values=(index+1,page.get("concept","Blank page"),status))
        if book["pages"]:
            table.selection_set("0")
        table.bind("<<TreeviewSelect>>",preview)
        canvas.bind("<Configure>",preview)
        canvas.bind("<Double-1>",lambda _:self.safe(fullscreen))
        mode_switch.bind("<<ComboboxSelected>>",preview)
        if mode=="editor":
            drag = [""]
            def drop(event):
                target = table.identify_row(event.y)
                if drag[0] and target:
                    self.safe(lambda:arrange(int(drag[0]),int(target)))
                drag[0] = ""
            table.bind("<ButtonPress-1>",lambda e:drag.__setitem__(0,table.identify_row(e.y)),add=True)
            table.bind("<ButtonRelease-1>",drop,add=True)
            actions = (("Export",self.open_export,True),("Import images",import_images),
                       ("Insert blank",lambda:self.edit(book,lambda b:b["pages"].append({}))),
                       ("Placement",placement),("Undo",lambda:self.history(False)),("Redo",lambda:self.history(True)))
        elif mode=="review":
            actions = (("Approve selected",lambda:mark(True),True),("Gallery",gallery),("Reject",lambda:mark(False)),
                       ("Replace",lambda:import_images(True)),("Clean image",adjust),("Regenerate",reset_images),
                       ("Warnings",lambda:messagebox.showinfo("Quality warnings",
                         "\n".join(book["pages"][first()].get("warnings",[])) or "No automated warnings",parent=self.root)))
        else:
            actions = (("Queue approved",lambda:self.enqueue(book),True),("Approve concepts",lambda:mark(True)),
                       ("Edit prompt",prompt),("New concept",refresh_concept),("Reset image",reset_images),("Import",import_images))
        for action in actions:
            self.button(bar,*action).pack(side="left",padx=(0,4))
        foot = ttk.Frame(left)
        foot.pack(fill="x",pady=4)
        for action in (("Remove",remove),("↑",lambda:arrange(first(),first()-1)),
                       ("↓",lambda:arrange(first(),first()+1))):
            self.button(foot,*action).pack(side="left",padx=2)
        if mode=="editor":
            self.button(foot,"Duplicate",lambda:self.edit(book,lambda b:b["pages"].insert(
                first()+1,copy.deepcopy(b["pages"][first()])))).pack(side="left",padx=2)

    def open_export(self):
        book = self.book()
        self.idle(book)
        answer = messagebox.askyesnocancel("Export","Export approved print package?\n"
                                          "Choose No for a draft review package.",parent=self.root)
        if answer is None:
            return
        if answer:
            if any(page.get("processed") and not page.get("approved") for page in book["pages"]):
                raise ValueError("Approve all illustrations in Quality Review first.")
            if not messagebox.askyesno("Final human review","Have you inspected the interior, cover and commercial "
                                       "permissions and confirmed they are ready?",parent=self.root):
                return
            book["approved"] = True
            self.db.save(book)
        destination = filedialog.askdirectory(initialdir=book.get("output_folder") or self.db.setting("export") or None)
        if not destination:
            return
        zipped = messagebox.askyesno("Package options","Also create a ZIP package?",parent=self.root)
        self.background(lambda:export(book,self.db.assets(book),destination,draft=not answer,zipped=zipped),
                        lambda path:messagebox.showinfo("Export verified",str(path),parent=self.root))

    def covers(self):
        book = self.book()
        read = self.form([
            ("Template",book.get("cover","Meadow"),tuple(COVERS)),
            ("Title alignment",book.get("cover_alignment","left"),("left","centre")),
            ("Background",book.get("background",""),None),
            ("Title size",book.get("cover_title_size",150),None),
            ("Back cover",book.get("back_cover",""),None),
            ("Spine title","Yes" if book.get("spine_text") else "No",("No","Yes")),
            ("Front illustration (0 auto)",book.get("front_art",0),None),
            ("Back illustration (0 auto)",book.get("back_art",0),None),
        ])
        def preview():
            size = int(read("Title size"))
            if not 24<=size<=250:
                raise ValueError("Choose a title size from 24 to 250.")
            front_art = int(read("Front illustration (0 auto)"))
            back_art = int(read("Back illustration (0 auto)"))
            count = sum(bool(page.get("processed")) for page in book["pages"])
            if not (0<=front_art<=count and 0<=back_art<=count):
                raise ValueError(f"Choose a cover illustration number from 0 to {count}.")
            colour = read("Background")
            if colour:
                Image.new("RGB",(1,1),colour)
            self.edit(book,lambda b:b.update(cover=read("Template"),cover_alignment=read("Title alignment"),
                    background=colour,cover_title_size=size,back_cover=read("Back cover"),
                    spine_text=read("Spine title")=="Yes",front_art=front_art,back_art=back_art),refresh=False)
            snapshot = copy.deepcopy(book)
            def generate():
                with tempfile.TemporaryDirectory(dir=self.db.root) as folder:
                    path = Path(folder)
                    cover(snapshot,self.db.assets(snapshot),path/"cover.pdf",path/"cover.png")
                    with Image.open(path/"cover.png") as image:
                        return ImageOps.contain(image,(390,470))
            def display(image):
                if picture.winfo_exists():
                    picture.photo = ImageTk.PhotoImage(image)
                    picture.configure(image=picture.photo)
            self.background(generate,display)
        def export_cover():
            self.idle(book)
            folder = filedialog.askdirectory(title="Cover destination")
            if not folder:
                return
            path = Path(folder)
            pdf, png = path/"Full_Cover.pdf", path/"Front_Cover.png"
            if pdf.exists() or png.exists():
                raise ValueError("Choose an empty folder for the cover files.")
            def generate():
                verify_pdf(pdf,1,cover(book,self.db.assets(book),pdf,png))
                return path
            self.background(generate,lambda result:messagebox.showinfo(
                "Cover exported",str(result),parent=self.root))
        self.tools(("Save and preview",preview,True),("Export cover",export_cover),
                   ("Export package",self.open_export))
        picture = ttk.Label(self.body)
        picture.pack(fill="both",expand=True)

    def publishing(self):
        book = self.book()
        data = listing(book)
        fields = [("Listing title",data["title"],None),("Subtitle",data["subtitle"],None),
                  ("Description",data["description"],None),("Copyright",book.get("copyright",""),None),
                  ("Introduction",book.get("introduction",""),None),("Closing page",book.get("closing",""),None)]
        fields.extend((f"Keyword {i}",value,None) for i,value in enumerate(data["keywords"],1))
        read = self.form(fields)
        self.note("\n".join(data["category_suggestions"]+data["checklist"])).pack(anchor="w",pady=8)
        def save():
            data.update(title=read("Listing title"),subtitle=read("Subtitle"),description=read("Description"),
                        keywords=[read(f"Keyword {i}") for i in range(1,8)])
            self.edit(book,lambda b:b.update(listing=data,copyright=read("Copyright"),
                                            introduction=read("Introduction"),closing=read("Closing page")))
        self.tools(("Save publishing details",save,True),("Export package",self.open_export))

    def calculator(self):
        read = self.form([
            ("Marketplace","USD",tuple(RULES["markets"])+("INR",)),("List price","9.99",None),
            ("Pages","64",None),("Trim width","8.5",None),("Trim height","11",None),
            ("Printing cost override","",None),("Ad cost per sale","0",None),
            ("Fixed costs","0",None),("Scenario copies","100",None),("Exchange rate","1",None),
        ])
        def calculate():
            cost = read("Printing cost override")
            result = royalty(read("Marketplace"),float(read("List price")),int(read("Pages")),
                             (float(read("Trim width")),float(read("Trim height"))),float(read("Ad cost per sale")),
                             float(read("Fixed costs")),int(read("Scenario copies")),float(cost) if cost else None,
                             float(read("Exchange rate")))
            output.configure(text=(
                f"Printing cost  {result['currency']} {result['printing']:.2f}\n"
                f"Estimated minimum list price  {result['estimated_minimum_list_price']:.2f}\n"
                f"Per sale  {result['royalty_per_sale']:.2f} royalty, {result['profit_per_sale']:.2f} profit\n"
                f"Break-even copies  {result['break_even_sales']}\n"
                f"Scenario profit  {result['scenario_profit']:.2f}\n"
                f"Converted scenario profit  {result['converted_scenario_profit']:.2f}\n"
                f"Verified {result['verified_on']}  ·  Estimated for black ink"))
        self.tools(("Calculate",calculate,True))
        output = self.note("")
        output.pack(anchor="w",pady=12)
        calculate()

    def restore(self):
        chosen = filedialog.askopenfilename(title="Select exported Project.json",filetypes=[("JSON","*.json")])
        if not chosen:
            return
        source = Path(chosen)
        if source.stat().st_size > 2_000_000:
            raise ValueError("Project manifest is too large.")
        raw = json.loads(source.read_text(encoding="utf-8-sig"))
        fields = ("title","author","theme","age","trim","paper","single_sided","bleed")
        data = {field:raw[field] for field in fields}
        trim(data)
        if data["paper"] not in RULES["spine"] or len(raw["pages"])>400:
            raise ValueError("Unsupported project format.")
        with tempfile.TemporaryDirectory(dir=self.db.root) as temporary:
            folder = Path(temporary)
            pages = []
            for page in raw["pages"]:
                if page.get("processed"):
                    name = page["original"]
                    if Path(name).name!=name or ":" in name or "\\" in name or not name.endswith("-original.png"):
                        raise ValueError("Invalid asset path.")
                    image = read_image(source.parent/"Illustrations"/"Original"/name)
                    result = process(image,folder,[p["hash"] for p in pages if "hash" in p])
                    pages.append({**result,"concept":str(page.get("concept","Imported asset")),
                                  "licence":str(page.get("licence","Unverified"))})
                elif page.get("prompt"):
                    pages.append({"prompt":str(page["prompt"]),"concept":str(page.get("concept","")),
                                  "seed":int(page.get("seed",0))})
                else:
                    pages.append({})
            book = self.db.create(data)
            destination = self.db.assets(book)
            for file in folder.iterdir():
                file.replace(destination/file.name)
            book["pages"] = pages
            self.db.save(book)
        self.book_id = book["id"]
        self.show("editor")
