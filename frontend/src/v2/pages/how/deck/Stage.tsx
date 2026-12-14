// A 1600 by 900 stage scaled as one piece to fit its container, centred. The container clips, so focus cannot scroll it.
import {
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
  type ReactNode,
} from "react";

export const STAGE_W = 1600;
export const STAGE_H = 900;

interface Fit {
  scale: number;
  left: number;
  top: number;
}

export function fitOf(width: number, height: number): Fit {
  const scale = Math.min(width / STAGE_W, height / STAGE_H);
  return {
    scale,
    left: (width - STAGE_W * scale) / 2,
    top: (height - STAGE_H * scale) / 2,
  };
}

interface StageProps {
  children: ReactNode;
  onClick?: (event: MouseEvent<HTMLDivElement>) => void;
}

export default function Stage({ children, onClick }: StageProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState<Fit>({ scale: 1, left: 0, top: 0 });

  useLayoutEffect(() => {
    const box = ref.current;
    if (!box) return undefined;
    const measure = () => {
      const { width, height } = box.getBoundingClientRect();
      setFit(fitOf(width, height));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={ref} className="dk-view" onClick={onClick}>
      <div
        className="dk-canvas"
        style={{
          left: fit.left,
          top: fit.top,
          transform: `scale(${fit.scale})`,
        }}
      >
        {children}
      </div>
    </div>
  );
}
