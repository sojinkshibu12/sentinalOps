import { useEffect, useState } from "react";
import { api } from "./data";
import {
  LineChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  YAxis,
  XAxis,
  CartesianGrid,
} from "recharts";

type Reading = {
  time: number;
  cpu: number;
  rss: number;
  memory: number;
  rate: number;
  latency: number;
  errors: number;
};
const time = (stamp: number) => new Date(stamp).toLocaleTimeString("en-GB");
export function ShopUsage() {
  const [points, setPoints] = useState<Reading[]>([]);
  const [offline, fail] = useState(false);
  useEffect(() => {
    let open = true,
      timer: number;
    async function load() {
      try {
        const point = await api<Reading>("demo/coffee-shop/usage");
        if (open) {
          setPoints((old) => [
            ...old.filter((p) => p.time > point.time - 120000),
            point,
          ]);
          fail(false);
        }
      } catch {
        if (open) {
          fail(true);
          setPoints([]);
        }
      } finally {
        if (open) timer = window.setTimeout(load, 2000);
      }
    }
    void load();
    return () => {
      open = false;
      clearTimeout(timer);
    };
  }, []);
  const last = points.at(-1);
  return (
    <section
      className="panel box shopUsage"
      aria-label="Fieldwork Coffee live usage"
    >
      <div className="between">
        <h3>Fieldwork Coffee · Process usage</h3>
        <small>
          {offline
            ? "Unavailable"
            : last
              ? "Live · " + time(last.time)
              : "Connecting…"}
        </small>
      </div>
      {last && (
        <>
          <div className="shopValues">
            <span>
              CPU <strong>{(last.cpu * 100).toFixed(2)}%</strong>
            </span>
            <span>
              Memory <strong>{last.rss.toFixed(2)} MiB</strong> (
              {(last.memory * 100).toFixed(2)}%)
            </span>
            <span>
              Requests <strong>{last.rate.toFixed(2)}/s</strong>
            </span>
            <span>
              p95 latency <strong>{last.latency.toFixed(2)} ms</strong>
            </span>
            <span>
              Errors <strong>{(last.errors * 100).toFixed(2)}%</strong>
            </span>
          </div>
          <ResponsiveContainer width="100%" height={170}>
            <LineChart
              data={points}
              margin={{ top: 8, right: 0, left: 0, bottom: 0 }}
            >
              <CartesianGrid vertical={false} strokeDasharray="3 5" />
              <XAxis
                dataKey="time"
                tickFormatter={time}
                minTickGap={42}
                fontSize={11}
              />
              <YAxis
                yAxisId="cpu"
                width={58}
                unit="%"
                stroke="#485be1"
                fontSize={11}
                domain={[0, "auto"]}
              />
              <YAxis
                yAxisId="ram"
                orientation="right"
                width={78}
                unit=" MiB"
                stroke="#008665"
                fontSize={11}
                domain={[0, "auto"]}
              />
              <Tooltip
                labelFormatter={(v) => time(Number(v))}
                formatter={(v, name) => [
                  Number(v).toFixed(2) + (name === "CPU" ? "%" : " MiB"),
                  name,
                ]}
              />
              <Line
                yAxisId="cpu"
                dataKey={(p: Reading) => p.cpu * 100}
                name="CPU"
                stroke="#485be1"
                strokeWidth={2}
                dot={points.length === 1}
                isAnimationActive={false}
              />
              <Line
                yAxisId="ram"
                dataKey="rss"
                name="Memory"
                stroke="#008665"
                strokeWidth={2}
                dot={points.length === 1}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
          <small>
            Shop process · CPU and RAM as shares of WSL capacity · Traffic and
            latency over the last 30 seconds
          </small>
        </>
      )}
    </section>
  );
}
