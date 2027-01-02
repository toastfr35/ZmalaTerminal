"""Carousel portraits and notification icons. The controller owns state and renderer lifetime."""
from collections import OrderedDict
from dataclasses import dataclass
import logging
import math
import os
import sys
import time
import tkinter as tk
import unicodedata
from zmala_terminal.common.model import State
from zmala_terminal.common.carousel import CarouselLayout, carousel_contacts, CONTACT_STATUS_HEIGHT, TV_CARD, call_entries
from zmala_terminal.common.configuration import ROOT
from zmala_terminal.common.theme import BG, FG, MUTED, GREEN, RED, PANEL, ACCENT, BADGE_RED, BADGE_WHITE

STATUS_HEIGHT = CONTACT_STATUS_HEIGHT
ZOOM_STEPS = 12
# The centre and both neighbours zoom. Outer cards only translate.
MAX_POSES = 3 * ZOOM_STEPS + 10


@dataclass
class CardPose:
    tag: str
    x: float
    images: list


class CarouselView:
    gpu_cards = None
    gpu_failed = False

    def close_gpu(self):
        if self.gpu_cards:
            self.gpu_cards.close()
            self.gpu_cards = None

    def disable_gpu(self, error):
        logging.warning("Carousel using Tk: %s", error)
        self.gpu_failed = True
        self.close_gpu()

    def prepare_gpu(self, neighbours, layout, width, height):
        if self.gpu_failed or sys.platform != 'linux' or os.getenv('ZMALA_GPU_CAROUSEL') != '1':
            return False
        # Keep callback flags on the complete Tk renderer.
        if any(p is not TV_CARD and self.model.incoming_callback(p) for p in neighbours):
            return False
        try:
            from zmala_terminal.linux.gpu_carousel import CardSurface
            if not self.gpu_cards:
                self.gpu_cards = CardSurface(self, width, height)
            if len(self.model.contacts) <= 2:
                neighbours = [*neighbours, None]
            jobs = {self.pose_key(person, step): (person, step)
                    for person in neighbours for step in (0, ZOOM_STEPS)}
            self.gpu_cards.retain(set(jobs))
            for key, (person, step) in jobs.items():
                if key not in self.gpu_cards.cards:
                    pose = self.poses.get(key) or self.build_pose(key, person, step, layout, width, height)
                    self.gpu_cards.prepare(key, pose)
                    return True
        except Exception as error:
            self.disable_gpu(error)
        return False

    def gpu_frame(self, cards, layout):
        if not self.gpu_cards:
            return False
        layers = [(self.pose_key(p, 0), self.pose_key(p, ZOOM_STEPS), slot) for p, slot in cards]
        if any(a not in self.gpu_cards.cards or b not in self.gpu_cards.cards for a, b, _ in layers):
            return False
        try:
            keys = [(self.pose_key(p, 0), self.pose_key(p, ZOOM_STEPS))
                    for p in self.carousel_motion.contacts]
            empty = (self.pose_key(None, 0), self.pose_key(None, ZOOM_STEPS))
            self.gpu_cards.animate(self.carousel_motion, keys, layout, empty)
            return True
        except Exception as error:
            self.disable_gpu(error)
            return False

    # @llr LLR-TERM-UI-019
    def prepare_motion(self, entries, position, layout, width, height):
        """Build one nearby pose per idle interval. Never queue work during a move."""
        radius = layout.slots//2
        neighbours = [entries[(position+j) % len(entries)] for j in range(-radius-1, radius+2)]
        signature = (layout, tuple(self.pose_key(person, 0) for person in neighbours))
        if signature == getattr(self, 'motion_signature', None):
            return
        self.motion_signature = signature
        jobs = [(person, step) for step in (0, ZOOM_STEPS, *range(1, ZOOM_STEPS))
                for j, person in enumerate(neighbours) if not step or abs(j-radius-1) <= 1]

        settled = [p for p in neighbours[radius:radius+3] if p is not TV_CARD and p.get('photo')]

        def warm():
            if (self.closed or self.motion_signature != signature or self.carousel_motion
                    or self.model.state != State.HOME or not self.avatar.winfo_ismapped()):
                self.motion_jobs = None
                return
            if self.prepare_gpu(neighbours, layout, width, height):
                self.motion_jobs = self.root.after(12, warm)
                return
            if settled:
                self.contact_image(settled.pop(), int(layout.portrait_size), '#211e32')
                self.motion_jobs = self.root.after(25, warm)
                return
            if self.gpu_cards and all(self.pose_key(p, 0) in self.gpu_cards.cards for p in neighbours):
                self.motion_jobs = None
                return
            while jobs:
                person, step = jobs.pop(0)
                key = self.pose_key(person, step)
                if key not in self.poses:
                    self.build_pose(key, person, step, layout, width, height)
                    self.motion_jobs = self.root.after(25, warm)
                    return
            self.motion_jobs = None

        if getattr(self, 'motion_jobs', None):
            self.root.after_cancel(self.motion_jobs)
        self.motion_jobs = self.root.after(40, warm)

    def pose_key(self, person, step):
        if person is None:
            return (None, step)
        if person is TV_CARD:
            return ('tv', step)
        assistant = getattr(self, 'assistant', None)
        if assistant and person is assistant.card:
            return ('local:astrid', step)
        return (person['id'], person['name'], person.get('photo'), step, self.contact_presence(person),
                self.model.notification_count(person['id']), bool(self.model.pending_callback(person)),
                bool(self.model.incoming_callback(person)))

    def build_pose(self, key, person, step, layout, width, height):
        # Draw with the regular card renderer to keep shaped labels, alerts and presence.
        tag = 'pose-' + str(self.pose_serial)
        self.pose_serial += 1
        photos, labels = self.current_photos, self.current_text_images
        self.current_photos, self.current_text_images = [], []
        self.preparing_pose = True
        self.endpoint_pose = step in (0, ZOOM_STEPS)
        before = len(self.avatar.find_all())
        try:
            slot = 1-step/ZOOM_STEPS
            self.draw_card(person, slot, -width-layout.offset(slot), height/2, width, height, True, layout)
            for item in self.avatar.find_all()[before:]:
                self.avatar.itemconfigure(item, tags=('motion-cache', tag), state='hidden')
            pose = CardPose(tag, -width, self.current_photos + self.current_text_images)
        finally:
            self.preparing_pose = False
            self.endpoint_pose = False
            self.current_photos, self.current_text_images = photos, labels
        if len(self.poses) >= MAX_POSES:
            _, old = self.poses.popitem(last=False)
            self.avatar.delete(old.tag)
        self.poses[key] = pose
        return pose

    def move_cards(self, cards, layout, width, height):
        used = set()
        for person, slot in sorted(cards, key=lambda card: abs(card[1]), reverse=True):
            step = round(max(0, 1-abs(slot))*ZOOM_STEPS)
            key = self.pose_key(person, step)
            if key in used:
                key = (*key, 'wrap')
            used.add(key)
            pose = self.poses.get(key) or self.build_pose(key, person, step, layout, width, height)
            self.poses.move_to_end(key)
            x = width/2 + layout.offset(slot)
            self.avatar.move(pose.tag, x-pose.x, 0)
            pose.x = x
            self.avatar.itemconfigure(pose.tag, state='normal')
            self.avatar.tag_raise(pose.tag)
            self.shown_poses.append(pose.tag)

    @property
    def moving_card(self):
        return self.carousel_motion or getattr(self, 'preparing_pose', False)

    @property
    def simplified_pose(self):
        # Both GPU endpoints must match the resting canvas, including fonts
        # and portrait filtering. Only intermediate Tk sizes use shortcuts.
        return self.moving_card and not getattr(self, 'endpoint_pose', False)

    def draw_avatar(self, contact):
        width, height = max(700, self.avatar.winfo_width()), max(120, self.avatar.winfo_height())
        signature = (width, height, self.language, repr(contact)) if self.model.state == State.RINGING else None
        if signature and signature == getattr(self, 'ring_signature', None):
            self.animate_ringing(time.monotonic())
            return
        self.ring_signature = signature
        s = getattr(self, 'ui_scale', 1)
        accelerated = (s == 1.5 and isinstance(self.avatar, tk.Canvas) and self.model.state == State.HOME
                       and not self.setup_stage)
        if not hasattr(self, 'poses'):
            self.poses = OrderedDict()
            self.pose_serial = 0
            self.shown_poses = []
        for tag in self.shown_poses:
            self.avatar.itemconfigure(tag, state='hidden')
        self.shown_poses.clear()
        if self.poses:
            previous_items = self.avatar.find_withtag('!motion-cache')
        else:
            previous_items = self.avatar.find_all()
        if getattr(self, 'scene', None) and not self.setup_stage and self.root.winfo_width() >= 100:
            geometry = (self.root.winfo_width(), self.root.winfo_height(),
                        self.avatar.winfo_rootx()-self.root.winfo_rootx(),
                        self.avatar.winfo_rooty()-self.root.winfo_rooty())
            linen = self.avatar.find_withtag('linen')
            if linen and geometry == getattr(self, 'linen_geometry', None):
                previous_items = tuple(item for item in previous_items if item not in linen)
            else:
                self.scene.background(self.avatar, *geometry)
                self.linen_geometry = geometry
        self.current_photos = []
        self.current_text_images = []
        center_x, center_y = width / 2, height / 2
        idle = self.model.state == State.HOME
        entries, position = call_entries(self)
        layout = CarouselLayout.fit(width/s, height/s, len(entries),
                                    (self.model.config or {}).get('carousel_portraits', 3))
        layout = CarouselLayout(layout.slots, layout.portrait_size*s, layout.spacing*s)
        context = None
        if accelerated:
            layout = CarouselLayout(layout.slots, layout.portrait_size*.92, layout.spacing)
            directory = tuple((p['id'], p.get('photo')) for p in self.model.contacts)
            context = (layout, width, height, self.language, directory)
        if context != getattr(self, 'pose_context', None):
            self.close_gpu()
            self.avatar.delete('motion-cache')
            self.poses.clear()
            self.motion_signature = None
            self.pose_context = context
        if self.model.state == State.RINGING:
            if self.ringing_started is None:
                self.ringing_started = time.monotonic()
            for index in range(2):
                self.avatar.create_oval(0, 0, 1, 1, outline=GREEN, width=3*s,
                                        tags=('ring-pulse', 'ring-pulse-'+str(index)))
        else:
            self.ringing_started = None
            self.ring_geometry = None
        if idle and self.carousel_motion:
            cards = self.carousel_motion.frames(time.monotonic(), layout.slots)
        else:
            if not idle:
                self.carousel_motion = None
            people = carousel_contacts(entries, position, layout.slots) if idle else [None, contact, None]
            center = len(people)//2
            cards = [(person, float(index-center)) for index, person in enumerate(people) if idle or index == center]
        # Draw the larger cards last so overlapping moving cards remain legible.
        if accelerated and self.carousel_motion:
            self.motion_signature = None
            if self.gpu_frame(cards, layout):
                return
            self.move_cards(cards, layout, width, height)
        else:
            for person, slot in sorted(cards, key=lambda card: abs(card[1]), reverse=True):
                self.draw_card(person, slot, center_x, center_y, width, height, idle, layout)
            if accelerated and not self.carousel_motion and len(entries) >= 2:
                self.prepare_motion(entries, position, layout, width, height)
        if accelerated and self.carousel_motion and self.avatar.find_withtag('nav-arrow'):
            arrows = self.avatar.find_withtag('nav-arrow')
            previous_items = tuple(item for item in previous_items if item not in arrows)
            self.avatar.tag_raise('nav-arrow')
        elif idle:
            color = ACCENT if len(entries) > 1 else '#364258'
            self.avatar.create_text(26*s, center_y, text='‹', fill=color, font=('Segoe UI', round(52*s)), tags='nav-arrow')
            self.avatar.create_text(width-26*s, center_y, text='›', fill=color, font=('Segoe UI', round(52*s)), tags='nav-arrow')
        self.draw_corner_notification(self.model.notification_total if idle and not self.setup_stage else 0)
        # Keep Tk fonts alive until their replacements exist; deleting every
        # item first makes Tk reload expensive fallback fonts on each frame.
        if previous_items:
            self.avatar.delete(*previous_items)
        if self.gpu_cards and self.gpu_cards.visible:
            surface = self.gpu_cards
            motion = self.carousel_motion

            def reveal_canvas():
                if self.gpu_cards is surface and self.carousel_motion is motion:
                    surface.hide()

            self.root.after_idle(reveal_canvas)
        if self.model.state == State.RINGING:
            self.ring_geometry = (center_x, center_y, height)
            self.next_ring_frame = 0
            self.animate_ringing(time.monotonic())

    def animate_ringing(self, now):
        """Move existing canvas items; portraits and shaped labels stay alive."""
        if now < getattr(self, 'next_ring_frame', 0) or not getattr(self, 'ring_geometry', None):
            return
        self.next_ring_frame = now + 1/30
        x, y, height = self.ring_geometry
        s = getattr(self, 'ui_scale', 1)
        size = min(240*s, height-40*s)
        elapsed = now - self.ringing_started
        for index, offset in enumerate((0, .5)):
            phase = (elapsed/1.8+offset)%1
            maximum = max(8, height/2-8)
            inner = min(size/2+18*s, maximum*.72)
            radius = inner + (maximum-inner)*phase
            tag = 'ring-pulse-'+str(index)
            self.avatar.coords(tag, x-radius, y-radius, x+radius, y+radius)
            self.avatar.itemconfigure(tag, outline=self.blend_color(BG, GREEN, (1-phase)*.65))
        border = self.blend_color('#31594e', GREEN, .5+.5*math.sin(elapsed*3.5))
        self.avatar.itemconfigure('ring-card', outline=border)

    # @llr LLR-TERM-UI-014
    def draw_card(self, person, slot, center_x, center_y, width, height, idle, layout=None):
        """Draw one interpolated carousel slot; portrait/text references live until the next frame."""
        s = getattr(self, 'ui_scale', 1)
        focus = max(0.0, 1.0-abs(slot))
        selected = focus > .5
        layout = layout or CarouselLayout.fit(width, height, len(self.model.contacts),
                                    (self.model.config or {}).get('carousel_portraits', 3))
        size = min(layout.portrait_size*(.5+.5*focus), max(40, height-(92+STATUS_HEIGHT)*s)) if idle else min((152+88*focus)*s, height - (90-50*focus)*s)
        x, y = center_x+(layout.offset(slot) if idle else width*.29*slot), center_y-(50 if s == 1.5 else 42)*s if idle else center_y-12*(1-focus)
        padding = (12+2*focus)*s
        bottom = y+size/2+padding+44*s*(1 if idle else 1-focus)+(STATUS_HEIGHT*s if idle and person else 0)
        assistant = getattr(self, 'assistant', None)
        is_assistant = assistant is not None and person is assistant.card
        if person is TV_CARD:
            self.draw_tv_shortcut(x, y, size, padding, bottom, selected)
            return
        ringing = self.model.state == State.RINGING
        current = None if is_assistant else next((c for c in self.model.contacts if person and c['id'] == person['id']), person)
        available = is_assistant or self.contact_online(current)
        presence = 'available' if is_assistant else self.contact_presence(current)
        border = self.blend_color('#31594e', GREEN, .5+.5*math.sin((time.monotonic()-(self.ringing_started or 0))*3.5)) if ringing else ({'available': GREEN, 'push': '#388bff', 'offline': RED}[presence]) if idle else ACCENT
        self.avatar.create_rectangle(x-size/2-padding, y-size/2-padding, x+size/2+padding, bottom,
                                     fill='#211e32' if selected else PANEL,
                                     outline=border if selected or idle else '#2b3547', width=s*(4 if ringing or idle and selected else 2 if selected else 1),
                                     tags=('ring-card',) if ringing else ('contact-card',))
        # @llr LLR-TERM-UI-026
        target = idle and selected and not self.moving_card and person and not is_assistant
        if target:
            self.portrait_animation_target = (person['id'], int(size))
        image = self.contact_image(person, int(size), '#211e32' if selected else PANEL)
        if image:
            self.current_photos.append(image)
            tags = ('portrait-preview-target',) if target else ()
            self.avatar.create_image(x, y, image=image, tags=tags)
        else:
            self.avatar.create_oval(x-size*.4, y-size*.4, x+size*.4, y+size*.4,
                                    fill='#302943' if selected else '#253044', outline='')
            self.avatar.create_text(x, y, text=person['name'].strip()[0].upper() if person else '·',
                                    fill=ACCENT if selected else '#6d7b92', font=(self.font_family, max(10,int(size*.38)), 'bold'))
        if idle and person and not is_assistant and person['id'] in self.model.missed_calls:
            self.draw_missed_call(x+size/2-18, y-size/2+18, 22 if selected else 18, person['id'], count=self.model.notification_count(person['id']))
        # @llr LLR-TERM-HISTORY-022
        if idle and not is_assistant and self.model.pending_callback(person):
            badge = self.icon_renderer.callback(20 if selected else 16, ACCENT, BG)
            self.current_photos.append(badge)
            self.avatar.create_image(x-size/2+18, y-size/2+18, image=badge,
                                     tags=('callback-pending', 'callback-pending-'+person['id']))
        if idle and self.model.incoming_callback(current):
            self.draw_callback_flag(person, x, y, size, selected)
        # @llr LLR-TERM-UI-015
        if idle or focus < .8:
            text = person['name'] if person else '—'
            emphasize = idle and selected and not self.simplified_pose
            label_size = round((26 if emphasize else 16)*s)
            # Keep shaped labels reusable while cards resize. The smallest card
            # determines a width that remains inside every moving card; the
            # settled selection can use its full width for a larger name.
            label_width = int(layout.portrait_size*.5+15) if idle and not emphasize else int(size+15)
            color = FG if idle and selected else MUTED
            label = self.text_renderer.photo(text, self.font_family, label_size, '#211e32' if selected else PANEL, color, label_width, emphasize)
            while label.height() > 44*s and label_size > 10:
                label_size -= 1
                label = self.text_renderer.photo(text, self.font_family, label_size, '#211e32' if selected else PANEL, color, label_width, emphasize)
            shortened = text
            while label.height() > 44*s and shortened:
                shortened = shortened[:-1]
                label = self.text_renderer.photo(shortened+'…', self.font_family, label_size,
                                                 '#211e32' if selected else PANEL, color, label_width, emphasize)
            self.current_text_images.append(label)
            self.avatar.create_image(x, bottom-22*s-(STATUS_HEIGHT*s if idle and person else 0), image=label,
                                     tags=('contact-name', 'contact-name-'+person['id']) if person else ())
        if idle and person:
            label_width = min(layout.portrait_size*.5, max(40, height-154*s)) if self.simplified_pose else size
            self.draw_contact_status(x, bottom, size, padding, selected, available, label_width, presence,
                                     status_text=assistant.label if is_assistant else None)
        if ringing:
            phone = self.text_renderer.photo('☎', 'Segoe UI Symbol' if 'Segoe UI Symbol' in self.available_fonts else self.font_family,
                                              round(28*s), BG, GREEN, round(55*s))
            if getattr(self, "scene", None):
                from zmala_terminal.common.ui.scene import transparent
                phone = transparent(self.avatar, phone)
            self.current_text_images.append(phone)
            self.avatar.create_image(center_x+size/2+62*s, center_y, image=phone, tags='ring-phone')

    def draw_tv_shortcut(self, x, y, size, padding, bottom, selected):
        from PIL import Image, ImageOps, ImageTk
        from zmala_terminal.common.ui.scene import ART

        if not hasattr(self, 'tv_portrait'):
            with Image.open(ART / 'channels.png') as source:
                self.tv_portrait = ImageOps.fit(source.convert('RGB'), (600, 600))
            self.tv_sizes = {}
        s = getattr(self, 'ui_scale', 1)
        side = max(1, int(size))
        if side not in self.tv_sizes:
            if len(self.tv_sizes) >= ZOOM_STEPS + 1:
                self.tv_sizes.pop(next(iter(self.tv_sizes)))
            self.tv_sizes[side] = ImageTk.PhotoImage(self.tv_portrait.resize((side, side), Image.Resampling.BILINEAR))
        image = self.tv_sizes[side]
        self.current_photos.append(image)
        self.avatar.create_rectangle(x-size/2-padding, y-size/2-padding, x+size/2+padding, bottom,
                                     fill='#124579', outline=ACCENT if selected else '#31698f',
                                     width=s*(4 if selected else 2), tags='tv-shortcut')
        self.avatar.create_image(x, y, image=image, tags='tv-shortcut')
        self.avatar.create_text(x, (bottom+y+size/2)/2, text='TV', fill=FG,
                                font=(self.font_family, round((26 if selected else 20)*s), 'bold'), tags='tv-shortcut')

    # @llr LLR-TERM-HISTORY-022
    def draw_callback_flag(self, person, x, y, size, selected):
        background, ink = '#ffd166', '#1a2433'
        left, right, bottom = x-size/2, x+size/2, y+size/2
        height = min(64, max(40, size*.23))
        top = bottom-height
        tags = ('callback-received', 'callback-received-'+person['id'])
        self.avatar.create_rectangle(left, top, right, bottom, fill=background, outline='',
                                     tags=tags+('callback-banner',))
        flag_x, flag_y = left+10, top+height/2-12
        self.avatar.create_line(flag_x, flag_y, flag_x, flag_y+26, fill=ink, width=3,
                                tags=tags+('callback-flag',))
        self.avatar.create_polygon(flag_x, flag_y, flag_x+22, flag_y+3, flag_x+17, flag_y+11,
                                   flag_x, flag_y+8, fill=ink, outline='', tags=tags+('callback-flag',))
        text, font = self.text('callback_received'), 20 if selected else 14
        width = max(16, int(size-46))
        while True:
            label = self.text_renderer.photo(text, self.font_family, font, background, ink, width, True)
            if label.height() <= height-6 or font <= 11:
                break
            font -= 1
        while label.height() > height-6 and len(text) > 1:
            while text and unicodedata.category(text[-1]).startswith('M'):
                text = text[:-1]
            text = text[:-1].rstrip()
            label = self.text_renderer.photo(text+'…', self.font_family, font, background, ink, width, True)
        self.current_text_images.append(label)
        self.avatar.create_image(left+38+width/2, top+height/2, image=label,
                                 tags=tags+('callback-label',))

    # @llr LLR-TERM-NAV-005, LLR-TERM-UI-015
    def draw_contact_status(self, x, bottom, size, padding, selected, available, label_width=None, presence=None, status_text=None):
        presence = presence or ('available' if available else 'offline')
        color, background = {'available': (GREEN, '#193e31'), 'push': ('#388bff', '#152e50'),
                             'offline': (RED, '#41222a')}[presence]
        label_key = {'available': 'available', 'push': 'try_calling', 'offline': 'offline'}[presence]
        left, right = x-size/2-padding+3, x+size/2+padding-3
        s = getattr(self, 'ui_scale', 1)
        status_y = bottom-STATUS_HEIGHT*s/2
        self.avatar.create_rectangle(left, bottom-STATUS_HEIGHT*s+1, right, bottom-3,
                                     fill=background, outline='', tags=('contact-online' if available else 'contact-offline', 'presence-'+presence))
        self.avatar.create_text(left+16*s, status_y, text={'available': '✓', 'push': '?', 'offline': '×'}[presence], fill=color,
                                font=(self.font_family, round((20 if selected else 16)*s), 'bold'), tags='contact-status-symbol')
        font_size = round((23 if selected and not self.simplified_pose else 17)*s)
        # Reserve separate icon/text regions. The smallest moving card supplies
        # a stable text width, so shaping stays cached throughout the animation.
        label_width = max(16, int(min(right-left-40*s, (size if label_width is None else label_width)+2*padding-46*s)))
        text = status_text or self.text(label_key)
        label = self.text_renderer.photo(text, self.font_family, font_size, background, color, label_width, True)
        while label.height() > (STATUS_HEIGHT-8)*s and font_size > 11:
            font_size -= 1
            label = self.text_renderer.photo(text, self.font_family, font_size, background, color, label_width, True)
        shortened = text
        while label.height() > (STATUS_HEIGHT-8)*s and shortened:
            while shortened and unicodedata.category(shortened[-1]).startswith('M'):
                shortened = shortened[:-1]
            shortened = shortened[:-1].rstrip()
            label = self.text_renderer.photo(shortened+'…', self.font_family, font_size, background, color, label_width, True)
        self.current_text_images.append(label)
        self.avatar.create_image((left+30*s+right)/2, status_y, image=label, tags='contact-status-label')

    # @llr LLR-TERM-HISTORY-016
    def draw_corner_notification(self, count):
        if self.corner_notification_state == count:
            return
        self.corner_notification_state = count
        self.hidden_notifications.delete('all')
        if count:
            self.draw_missed_call(32, 28, 22, 'corner', canvas=self.hidden_notifications, count=count)
        else:
            self.hidden_notifications.create_image(24, 28, image=self.corner_logo, tags='zmala-logo')

    def draw_missed_call(self, x, y, radius, contact_id, canvas=None, count=0):
        canvas = self.avatar if canvas is None else canvas
        tags = ('missed-call', 'missed-call-'+contact_id)
        if count:
            tags += ('notification-count',)
        image = self.icon_renderer.missed_call(radius, BADGE_RED, BADGE_WHITE, count=count)
        if canvas is self.avatar:
            self.current_photos.append(image)
        else:
            self.corner_badge_image = image
        canvas.create_image(x, y, image=image, tags=tags)

    @staticmethod
    def blend_color(start, end, amount):
        return '#'+''.join(f'{round(int(start[i:i+2],16)*(1-amount)+int(end[i:i+2],16)*amount):02x}' for i in (1,3,5))

    # @llr LLR-TERM-UI-016
    def contact_image(self, contact, size, background=PANEL):
        if contact and contact.get('photo'):
            file = ROOT / 'data' / contact['photo'].lstrip('/')
            try:
                return self.text_renderer.portrait(file, size, background, fast=bool(self.simplified_pose))
            except (tk.TclError, RuntimeError, OSError, ValueError):
                pass
        return None
