import { useEffect, useId, useRef, useState } from 'react';
import { useLocalize } from '@librechat/client';
import { Play, RotateCcw, X } from 'lucide-react';
import type { Snake, Vector2D } from 'snake-game-engine';
import type { CSSProperties, ReactElement } from 'react';

const directions: Record<string, Vector2D> = {
  ArrowUp: { x: 0, y: -1 },
  ArrowDown: { x: 0, y: 1 },
  ArrowLeft: { x: -1, y: 0 },
  ArrowRight: { x: 1, y: 0 },
};

export default function Waiting({
  width,
  height,
}: {
  width: string;
  height: string;
}): ReactElement {
  const localize = useLocalize();
  const pattern = useId();
  const [mode, setMode] = useState<'idle' | 'play' | 'end'>('idle');
  const [score, setScore] = useState(0);
  const grid = useRef<SVGGElement>(null);
  const game = useRef<Snake<SVGCircleElement> | null>(null);
  const space = useRef<HTMLDivElement>(null);
  const origin = useRef<[number, number] | null>(null);
  const columns = 24;
  const rows = Math.max(
    10,
    Math.min(40, Math.round((columns * parseFloat(height)) / parseFloat(width))),
  );

  useEffect(() => {
    if (mode !== 'play' || !grid.current) return;
    let disposed = false;
    const layer = grid.current;
    layer.replaceChildren();
    setScore(0);
    space.current?.focus({ preventScroll: true });
    const draw = ({ x, y }: Vector2D, food: boolean) => {
      const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      dot.setAttribute('cx', String(x + 0.5));
      dot.setAttribute('cy', String(y + 0.5));
      dot.setAttribute('r', food ? '0.29' : '0.43');
      dot.setAttribute('class', food ? 'fill-text-secondary' : 'fill-text-primary');
      layer.appendChild(dot);
      return dot;
    };
    // No timer or game bundle is needed unless the user actually opens the game.
    void import('snake-game-engine')
      .then(({ Snake: Engine, Grid }) => {
        if (disposed) return;
        class WaitingSnake extends Engine<SVGCircleElement> {
          startCentered() {
            // The engine starts with one dot. Give this small waiting surface a readable silhouette.
            layer.replaceChildren();
            this.grid = new Grid<SVGCircleElement>(columns, rows);
            const x = Math.floor(columns / 2),
              y = Math.floor(rows / 2);
            this.snake = Array.from({ length: 4 }, (_, i) => ({ x: x - i, y }));
            for (const p of this.snake) this.grid.set(p, draw(p, false));
            this.lastFoodRendered = this.spawnFood();
            this.start();
          }
        }
        const instance = new WaitingSnake(
          {
            width: columns,
            height: rows,
            tickRate: 7,
            continuousSpace: true,
            scoreConfig: {
              foodMultiplier: 1,
              movementMultiplier: 0,
              useSnakeLength: false,
              onScoreUpdate: setScore,
            },
          },
          {
            cellSize: 1,
            snakeRenderer: (p) => draw(p, false),
            foodRenderer: (p) => draw(p, true),
            clearRenderer: (dot) => dot?.remove(),
          },
          () => {
            instance.stop();
            setMode('end');
          },
        );
        game.current = instance;
        instance.startCentered();
      })
      .catch(() => {
        if (!disposed) setMode('idle');
      });
    const onVisibility = () => {
      if (document.hidden) setMode('idle');
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      disposed = true;
      document.removeEventListener('visibilitychange', onVisibility);
      game.current?.stop();
      game.current = null;
    };
  }, [mode, rows]);

  const play = localize('com_ui_play_snake');
  return (
    <div
      ref={space}
      tabIndex={-1}
      data-image-wait={mode}
      className="bg-surface-secondary relative isolate aspect-(--wait-ratio) w-(--wait-width) max-w-full overflow-hidden rounded-lg outline-none"
      style={
        {
          '--wait-width': width,
          '--wait-ratio': `${parseFloat(width)} / ${parseFloat(height)}`,
        } as CSSProperties
      }
      onKeyDown={(e) => {
        if (mode !== 'play') return;
        if (e.key === 'Escape') {
          e.preventDefault();
          setMode('idle');
        } else if (directions[e.key]) {
          e.preventDefault();
          e.stopPropagation();
          if (!e.repeat) game.current?.setDirection(directions[e.key]);
        }
      }}
    >
      {mode === 'idle' ? (
        <>
          <svg
            aria-hidden="true"
            width="100%"
            height="100%"
            className="text-text-secondary absolute inset-0"
          >
            <defs>
              <pattern id={pattern} width="10" height="10" patternUnits="userSpaceOnUse">
                <circle cx="5" cy="5" r="1.4" fill="currentColor" />
              </pattern>
              <mask id={`${pattern}-dots`} className="[mask-type:alpha]">
                <rect width="100%" height="100%" fill={`url(#${pattern})`} />
              </mask>
              <linearGradient id={`${pattern}-wave`} x1="0" x2="1" y1="0" y2=".35">
                <stop offset="0" stopColor="currentColor" stopOpacity="0" />
                <stop offset=".5" stopColor="currentColor" />
                <stop offset="1" stopColor="currentColor" stopOpacity="0" />
              </linearGradient>
            </defs>
            <g mask={`url(#${pattern}-dots)`}>
              <rect width="100%" height="100%" fill="currentColor" opacity=".38" />
              <rect
                width="75%"
                height="100%"
                fill={`url(#${pattern}-wave)`}
                className="motion-reduce:hidden"
              >
                <animate attributeName="x" values="-75%;100%" dur="3s" repeatCount="indefinite" />
              </rect>
            </g>
          </svg>
          <button
            type="button"
            title={play}
            aria-label={play}
            onClick={() => setMode('play')}
            className="group absolute inset-0 flex items-end justify-end p-3 focus-visible:ring-2 focus-visible:ring-inset"
          >
            <Play
              size={16}
              className="text-text-secondary opacity-60 transition-opacity group-hover:opacity-100"
            />
          </button>
        </>
      ) : (
        <>
          <svg
            viewBox={`0 0 ${columns} ${rows}`}
            className="absolute inset-0 h-full w-full touch-none"
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              origin.current = [e.clientX, e.clientY];
            }}
            onPointerCancel={() => {
              origin.current = null;
            }}
            onPointerUp={(e) => {
              if (!origin.current) return;
              const dx = e.clientX - origin.current[0],
                dy = e.clientY - origin.current[1];
              origin.current = null;
              if (Math.max(Math.abs(dx), Math.abs(dy)) < 8) return;
              game.current?.setDirection(
                Math.abs(dx) > Math.abs(dy)
                  ? { x: Math.sign(dx), y: 0 }
                  : { x: 0, y: Math.sign(dy) },
              );
            }}
          >
            <svg width="100%" height="100%">
              <defs>
                <pattern id={pattern} width="1" height="1" patternUnits="userSpaceOnUse">
                  <circle cx=".5" cy=".5" r=".075" className="fill-text-secondary opacity-30" />
                </pattern>
              </defs>
              <rect width="100%" height="100%" fill={`url(#${pattern})`} />
            </svg>
            <g ref={grid} />
          </svg>
          <span className="text-text-secondary pointer-events-none absolute top-3 left-3 text-xs tabular-nums">
            {score}
          </span>
          <button
            type="button"
            aria-label={localize('com_ui_close')}
            title={localize('com_ui_close')}
            className="text-text-secondary absolute top-2 right-2 p-2"
            onClick={() => setMode('idle')}
          >
            <X size={16} />
          </button>
          {mode === 'end' && (
            <button
              type="button"
              title={play}
              aria-label={play}
              onClick={() => setMode('play')}
              className="bg-surface-primary absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full p-3"
            >
              <RotateCcw size={18} />
            </button>
          )}
        </>
      )}
    </div>
  );
}
