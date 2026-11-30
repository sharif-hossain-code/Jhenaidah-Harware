import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ServiceStatus } from "./service-status";

describe("ServiceStatus", () => {
  it("shows each dependency and the overall state", () => {
    render(
      <ServiceStatus
        result={{
          kind: "degraded",
          httpStatus: 503,
          requestId: "req-1",
          payload: {
            status: "degraded",
            service: "jhenaidah-api",
            checks: {
              database: { status: "ok", latency_ms: 3 },
              redis: { status: "error", latency_ms: 2000, error: "redis unavailable" },
            },
            time_zone: "Asia/Qatar",
            currency: "QAR",
          },
        }}
      />,
    );
    expect(screen.getByText("Degraded")).toBeInTheDocument();
    expect(screen.getByText("PostgreSQL").parentElement).toHaveTextContent("OK");
    expect(screen.getByText("Redis").parentElement).toHaveTextContent("Error");
    expect(screen.getByText("Asia/Qatar")).toBeInTheDocument();
    expect(screen.getByText("req-1")).toBeInTheDocument();
  });

  it("explains when the API is unreachable", () => {
    render(<ServiceStatus result={{ kind: "unreachable", error: "API could not be reached (TypeError)." }} />);
    expect(screen.getByText("Unreachable")).toBeInTheDocument();
    expect(screen.getByText(/could not be reached/)).toBeInTheDocument();
  });
});
