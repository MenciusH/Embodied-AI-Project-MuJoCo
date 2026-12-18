"""Per-episode dynamics, independent of placement and restored from model defaults."""
import mujoco as mj
import numpy as np


class Physics:
    def __init__(self, model, objects):
        self.names = [o["id"] for o in objects if o["kind"] == "cube"]
        self.bodies = [model.body(k).id for k in self.names]
        self.geoms = [model.geom(k).id for k in [*self.names, "table_collision"]]
        self.mass = model.body_mass[self.bodies].copy()
        self.inertia = model.body_inertia[self.bodies].copy()
        self.friction = model.geom_friction[self.geoms, 0].copy()

    def apply(self, model, seed, options):
        enabled = options.get("physics_enabled", False)
        if not isinstance(enabled, bool):
            raise ValueError("physics_enabled must be a boolean")

        only = options.get("physics_only")
        if only is not None:
            if enabled or only not in ("mass", "friction"):
                raise ValueError("physics_only requires mass or friction and physics_enabled=false")
            enabled = True

        def sample(key, stream, default):
            if not enabled or key not in options or (only and only != key.removesuffix("_scale")):
                return default
            bounds = np.asarray(options[key], dtype=float)
            if (bounds.shape != (2,) or not np.isfinite(bounds).all()
                    or not 0 <= bounds[0] <= bounds[1]
                    or (key == "mass_scale" and bounds[0] == 0)):
                raise ValueError(f"Invalid randomization.{key}")
            return float(np.random.default_rng([seed, stream]).uniform(*bounds))

        scale = sample("mass_scale", 1, 1.0)
        mu = sample("friction", 2, self.friction)
        model.geom_friction[self.geoms, 0] = mu
        if not np.array_equal(model.body_mass[self.bodies], self.mass * scale):
            model.body_mass[self.bodies] = self.mass * scale
            model.body_inertia[self.bodies] = self.inertia * scale
            # Recompute derived constants without overwriting live joint poses.
            mj.mj_setConst(model, mj.MjData(model))
        return dict(enabled=enabled, mass_scale=scale,
                    mass_kg=dict(zip(self.names, (self.mass * scale).tolist())),
                    friction=dict(zip([*self.names, "table_collision"],
                                      model.geom_friction[self.geoms, 0].tolist())))
