import math
from pathlib import Path
import pygame

C = {"bg": (18, 24, 34), "panel": (30, 41, 55), "line": (68, 85, 104), "text": (222, 233, 241), "muted": (148, 169, 185), "green": (88, 211, 158), "blue": (88, 157, 255), "red": (246, 120, 120)}

class MonitorUI:
    def __init__(self, config):
        pygame.init()
        cfg = config.get("ui", {})
        self.screen = pygame.display.set_mode((int(cfg.get("width", 1280)), int(cfg.get("height", 800))), pygame.RESIZABLE)
        pygame.display.set_caption("Decision Testing Monitor | Read-only")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("dejavusans", 19)
        self.small = pygame.font.SysFont("dejavusans", 14)
        self.map_cfg = config.get("map", {})
        self.map_surface = None
        map_file = Path(self.map_cfg.get("image", ""))
        if map_file.is_file():
            try:
                self.map_surface = pygame.image.load(str(map_file)).convert()
            except pygame.error:
                pass

    def text(self, value, x, y, color=None, small=False):
        font = self.small if small else self.font
        surface = font.render(str(value), True, color or C["text"])
        self.screen.blit(surface, (int(x), int(y)))

    def draw(self, state, events, mode, paused, storage_dropped, ros_dropped, playback_index=None):
        w, h = self.screen.get_size()
        self.screen.fill(C["bg"])
        pygame.draw.rect(self.screen, C["panel"], (12, 55, max(200, w-365), h-125), border_radius=8)
        pygame.draw.rect(self.screen, C["panel"], (w-340, 55, 328, h-125), border_radius=8)
        self.text("Decision Testing Monitor", 18, 15)
        self.text(f"{mode} | {state['connection']} | {'PAUSED' if paused else 'LIVE'}", w-360, 20, C["green"] if state["connection"]=="ONLINE" else C["muted"], True)
        area = pygame.Rect(25, 75, max(150, w-390), max(120, h-165))
        if self.map_surface:
            self.screen.blit(pygame.transform.smoothscale(self.map_surface, area.size), area.topleft)
        else:
            pygame.draw.rect(self.screen, (35, 51, 61), area)
            for i in range(1, 10):
                xx = area.left + i*area.width/10
                yy = area.top + i*area.height/10
                pygame.draw.line(self.screen, C["line"], (xx, area.top), (xx, area.bottom), 1)
                pygame.draw.line(self.screen, C["line"], (area.left, yy), (area.right, yy), 1)
        xmin = float(self.map_cfg.get("x_min", -10)); xmax = float(self.map_cfg.get("x_max", 10))
        ymin = float(self.map_cfg.get("y_min", -7)); ymax = float(self.map_cfg.get("y_max", 7))
        if xmax <= xmin or ymax <= ymin:
            xmax, ymax = xmin+1, ymin+1
        for i, (name, obj) in enumerate(sorted(state["entities"].items())):
            x = area.left + (obj["x"]-xmin)/(xmax-xmin)*area.width
            y = area.bottom - (obj["y"]-ymin)/(ymax-ymin)*area.height
            if not area.collidepoint(x, y):
                continue
            color = C["blue"] if i%2==0 else C["red"]
            pygame.draw.circle(self.screen, color, (int(x), int(y)), 9)
            tip = (x+19*math.cos(obj["yaw"]), y-19*math.sin(obj["yaw"]))
            pygame.draw.line(self.screen, color, (x,y), tip, 3)
            self.text(name, x+12, y-10, C["text"], True)
        sx = w-326
        self.text("STATE", sx, 75, C["green"])
        self.text(f"Revision: {state['revision']}", sx, 106, small=True)
        self.text(f"Sim time: {state['sim_time']}", sx, 131, small=True)
        self.text(f"Entities: {len(state['entities'])}", sx, 156, small=True)
        self.text(f"DB drops: {storage_dropped} | ROS drops: {ros_dropped}", sx, 181, small=True)
        self.text("BEHAVIOR TREE TEXT", sx, 219, C["green"])
        self.text(state["bt_text"][:34], sx, 249, small=True)
        self.text("DIAGNOSTICS", sx, 289, C["green"])
        for i, (key, value) in enumerate(list(state["diagnostics"].items())[:8]):
            self.text(f"{key[:18]}: {value['level']}", sx, 319+i*22, small=True)
        self.text("RECENT EVENTS", sx, 530, C["green"])
        for i, ev in enumerate(list(events)[-6:]):
            self.text(f"{ev.kind}: {str(ev.data)[:26]}", sx, 560+i*22, small=True)
        self.text("SPACE pause | R reset view | 1 demo | 2 live | P playback last run | LEFT/RIGHT step replay | ESC quit", 18, h-46, C["muted"], True)
        if playback_index is not None:
            self.text(f"Replay index: {playback_index}", 18, h-23, C["green"], True)
        pygame.display.flip()

    def close(self):
        pygame.quit()
