import sys, traceback
import dynamical_catalog as dc

def show(group=None):
    try:
        ds = dc.open("noaa-hrrr-forecast-48-hour-virtual", group=group, chunks=None)
        print(f"\n=== GROUP={group!r} ===")
        print("dims:", dict(ds.sizes))
        print("data_vars:", list(ds.data_vars))
        print("coords:", list(ds.coords))
        return ds
    except Exception as e:
        print(f"\n=== GROUP={group!r} FAILED: {type(e).__name__}: {e}")
        traceback.print_exc()
        return None

root = show(None)
ml = show("model_level")
pl = show("pressure_level")

# hunt for soil in any plausible group name
for g in ["soil","land","surface","depth_below_land","subsurface","land_surface"]:
    show(g)
