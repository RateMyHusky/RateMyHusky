import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ArrowsClockwise } from "@phosphor-icons/react";
import { api } from "./account";
import { useAll } from "./data";
import { tint } from "./Fresh";
import { Card, Face, Title } from "./ui";

const N = 10;
const R = 50;
const at = (deg, r = R) => [50 + r * Math.sin((deg * Math.PI) / 180), 50 - r * Math.cos((deg * Math.PI) / 180)];

export default function Lucky() {
  const all = useAll();
  const still = useReducedMotion();
  const [list, setList] = useState(null);
  const [turn, setTurn] = useState(0);
  const [pick, setPick] = useState(null);
  const [spinning, setSpinning] = useState(false);
  const [failed, setFailed] = useState(false);

  const deal = useCallback(async () => {
    setPick(null);
    setFailed(false);
    const r = await api("/api/wheel-pool");
    const pool = (r.data?.professors || []).map((p) => all.by["p:" + p.slug]).filter((p) => p?.r != null);
    if (!pool.length) return setFailed(true);
    // Faces first, so the wheel isn't a ring of initials.
    setList([...pool.filter((p) => p.img), ...pool.filter((p) => !p.img)].slice(0, N));
  }, [all]);
  useEffect(() => void deal(), [deal]);

  const step = 360 / (list?.length || N);
  const spin = () => {
    const win = Math.floor(Math.random() * list.length);
    // Turn at least five times, then stop with the winner's middle under the pointer.
    const rest = (360 - (win + 0.5) * step) % 360;
    setTurn((t) => t - (t % 360) + 360 * 5 + rest);
    setPick(null);
    setSpinning(list[win]);
  };
  const stopped = () => spinning && (setPick(spinning), setSpinning(false));

  return (
    <main className="wrap lucky">
      <Title>Feeling lucky</Title>
      <h1>Feeling lucky?</h1>
      <p className="sub">Spin for one of the highest-rated professors.</p>
      {failed && <p className="err">Couldn’t load the wheel. Is the local backend running?</p>}
      {list && (
        <div className="stage">
          <div className="dial">
            <i className="pointer" />
            <motion.div className="wheel" animate={{ rotate: turn }} transition={{ duration: still ? 0 : 4.2, ease: [0.15, 0.85, 0.15, 1] }} onAnimationComplete={stopped}>
              <svg viewBox="0 0 100 100" aria-hidden="true">
                {list.map((p, i) => {
                  const [x1, y1] = at(i * step),
                    [x2, y2] = at((i + 1) * step);
                  return <path key={p.s} className={i % 2 ? "odd" : "even"} data-college={tint(p.co)} d={`M50 50L${x1} ${y1}A${R} ${R} 0 0 1 ${x2} ${y2}Z`} />;
                })}
              </svg>
              {list.map((p, i) => {
                const [x, y] = at((i + 0.5) * step, 36);
                return (
                  <span key={p.s} style={{ left: `${x}%`, top: `${y}%` }}>
                    <motion.i animate={{ rotate: -turn }} initial={false} transition={{ duration: still ? 0 : 4.2, ease: [0.15, 0.85, 0.15, 1] }}>
                      <Face p={p} />
                    </motion.i>
                  </span>
                );
              })}
            </motion.div>
            <button type="button" className="spin" disabled={!!spinning} onClick={spin}>{spinning ? "…" : "Spin"}</button>
          </div>
          <div className="won" aria-live="polite">
            <AnimatePresence mode="wait">
              {pick ? (
                <motion.div key={pick.s} initial={{ opacity: 0, scale: 0.85, y: 20 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ type: "spring", stiffness: 260, damping: 20 }}>
                  <Card p={pick} />
                </motion.div>
              ) : (
                <motion.p key="wait" className="sub" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>{spinning ? "Round it goes…" : "Your pick shows up here."}</motion.p>
              )}
            </AnimatePresence>
            <button type="button" className="btn" disabled={!!spinning} onClick={deal}><ArrowsClockwise /> New faces</button>
          </div>
        </div>
      )}
    </main>
  );
}
