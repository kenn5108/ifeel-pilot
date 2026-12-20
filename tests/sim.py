"""Simulation simple : chambre + split AUX à hystérésis, pilotage par I-FEEL."""
import sys, pathlib, math, random
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "custom_components" / "ifeel_pilot"))
from controller import RoomController, Inputs, Settings
from analytics import RoomStats, SlopeEstimator

def run(mode, text=9.0, hours=12, target=20.5, sp=21, profile="doux", seed=1):
    rnd = random.Random(seed)
    T = 20.0; q = 0.0; on = False; dt = 30
    ctl = RoomController(Settings()); st = RoomStats(); se = SlopeEstimator()
    Ts=[]; starts=0; sent=None; energy=0
    loss_k = 0.35  # 1/h
    for n in range(int(hours*3600/dt)):
        t = n*dt
        meas = round(T + rnd.gauss(0,0.03), 1)
        se.add(t, meas)
        if mode == "actuel":
            F = int(meas + 0.5)
        else:
            d = ctl.step(Inputs(now=t, room_temp=meas, target=target, split_setpoint=sp,
                     hvac_action="heating" if on else "idle", slope_h=se.slope_h(),
                     k_stop_h=st.learned.k_stop_h, k_start_h=st.learned.k_start_h, profile=profile))
            if d.started or d.stopped: st.on_call_change(t, meas, se.slope_h(), d.started)
            F = d.ifeel
            st.tick(t, "j", meas, target, on, "")
        # split AUX (réagit avec ~1 min de retard)
        if n % 2 == 0:
            if not on and F <= sp-1: on=True; starts+=1
            elif on and F >= sp+2: on=False
        pw = 0.0
        if on: pw = min(1.0, max(0.5, 0.55 + 0.15*(sp - F)))   # modulation inverter
        q += (pw*11.0 - q) * dt/240   # chaleur livrée avec retard (°C/h)
        T += (q - loss_k*(T-text)) * dt/3600
        energy += pw*dt/3600
        if t > 3600: Ts.append(T)
    m = sum(Ts)/len(Ts)
    return dict(mode=mode, profil=profile, moy=round(m,2), min=round(min(Ts),2), max=round(max(Ts),2),
                demarrages=starts, energie=round(energy,2), k_stop=st.learned.k_stop_h, depass=st.learned.overshoot)

if __name__ == "__main__":
    for ext in (9, 0, -8):
        print(f"--- ext {ext} °C")
        print(run("actuel", ext))
        for p in ("doux","normal","boost"):
            print(run("pilot", ext, profile=p))
