"""Build course objects in the LIBERO tabletop arena before MJCF compilation."""
from pathlib import Path
from .layout import fixed_xy
from xml.etree.ElementTree import SubElement
import numpy as np
from libero.libero.envs.bddl_base_domain import register_problem, TASK_MAPPING


def vec(a):
    return " ".join(map(str, a))


def texture_path(filename, assets):
    # LIBERO splits paths at "/" and may leave only the basename on Windows.
    path = Path(filename.replace("\\", "/"))
    if not path.is_absolute():
        path = Path(assets) / "textures" / path.name
    return path.resolve(strict=True).as_posix()


@register_problem
class Course_Tabletop(TASK_MAPPING["libero_tabletop_manipulation"]):
    def __init__(self, *args, course_config, **kwargs):
        self.course = course_config
        super().__init__(*args, **kwargs)

    def _load_objects_in_arena(self, arena):
        for texture in arena.asset.findall("texture[@file]"):
            texture.set("file", texture_path(texture.get("file"), self.custom_asset_dir))
        SubElement(arena.worldbody, "light", name="fill", directional="true",
                   pos="0 -1 2", dir="-.4 .8 -1", diffuse=".26 .26 .28",
                   specular="0 0 0", castshadow="false")
        colors = {"red": ".93 .065 .055 1", "green": ".045 .68 .28 1",
                  "yellow": "1 .78 .03 1", "blue": ".09 .42 .95 1"}
        for obj in self.course["objects"]:
            name = obj["id"]
            x, y, z = np.array(obj["size_m"]) / 2
            body = SubElement(arena.worldbody, "body", name=name)
            props = dict(type="box", group="1", rgba=colors[obj["color"]],
                         friction=vec([obj["friction"], .005, .0001]))
            if obj["kind"] == "cube":
                body.set("pos", vec([*fixed_xy(obj), self.table_offset[2]+z]))
                SubElement(body, "freejoint", name=name+"_free")
                inertia = obj["mass_kg"] * np.array([y*y+z*z,x*x+z*z,x*x+y*y])/3
                SubElement(body, "inertial", pos="0 0 0", mass=str(obj["mass_kg"]),
                           diaginertia=vec(inertia))
                SubElement(body, "geom", name=name, size=vec([x,y,z]),
                           mass=str(obj["mass_kg"]), **props)
                continue
            body.set("pos", vec(obj["position_m"]))
            a,b,c = np.array(obj["inner_size_m"])/2
            if not (0<a<x and 0<b<y and 0<c<z):
                raise ValueError("Invalid box cavity")
            parts = [([0,0,-c], [x,y,z-c])]
            for sign in (-1, 1):
                parts.extend([([sign*(x+a)/2,0,z-c],[(x-a)/2,y,c]),
                              ([0,sign*(y+b)/2,z-c],[a,(y-b)/2,c])])
            for i, (p, size) in enumerate(parts):
                props["rgba"] = ".32 .63 1 1" if i == 0 else colors[obj["color"]]
                SubElement(body, "geom", name=f"{name}_{i}", pos=vec(p),
                           size=vec(size), mass=str(obj["mass_kg"]/5), **props)

    def _check_success(self):
        # Native scene predicate only. Scoring stays in env.judge.
        task = self.course["task"]
        box = next(o for o in self.course["objects"] if o["id"] == task["place_id"])
        p = self.sim.data.get_body_xpos(task["target_id"]) - box["position_m"]
        x,y,h = box["inner_size_m"]
        top = box["size_m"][2]/2
        return bool(abs(p[0]) < x/2 and abs(p[1]) < y/2 and top-h <= p[2] <= top)


def calibrate(model, config, names):
    for logical, actual in names.items():
        spec = config["cameras"][logical]
        cam = model.camera(actual)
        ext = spec["extrinsics"]
        cam.pos[:] = ext["position_m"]
        cam.quat[:] = ext["quaternion_wxyz"]
        w,h = spec["resolution"]
        k = spec["intrinsics"]
        if k["fx"] != k["fy"] or (k["cx"],k["cy"]) != (w/2,h/2):
            raise ValueError("Expected centered camera with square pixels")
        cam.fovy[:] = np.degrees(2*np.arctan(h/(2*k["fy"])))
