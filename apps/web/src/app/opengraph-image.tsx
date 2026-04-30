import { ImageResponse } from "next/og";

export const alt = "OTDZEN - AI car buying negotiation for clean out-the-door quotes";
export const contentType = "image/png";
export const size = {
  height: 630,
  width: 1200,
};

export default function Image() {
  return new ImageResponse(
    (
      <div
        style={{
          alignItems: "stretch",
          background: "linear-gradient(135deg, #0c1530 0%, #102a3c 46%, #eaf6f8 100%)",
          color: "#0c1530",
          display: "flex",
          fontFamily: "Arial, sans-serif",
          height: "100%",
          justifyContent: "center",
          padding: 54,
          width: "100%",
        }}
      >
        <div
          style={{
            background: "rgba(255,255,255,0.92)",
            border: "1px solid rgba(255,255,255,0.58)",
            borderRadius: 44,
            boxShadow: "0 30px 90px rgba(0,0,0,0.20)",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            padding: 54,
            width: "100%",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ color: "#12b5cb", fontSize: 30, fontWeight: 800, letterSpacing: 3 }}>
                OTDZEN
              </div>
              <div style={{ color: "#63728b", fontSize: 25, letterSpacing: 2 }}>
                BUYER-SIDE AI NEGOTIATION
              </div>
            </div>
            <div
              style={{
                alignItems: "center",
                background: "#0c1530",
                borderRadius: 999,
                color: "white",
                display: "flex",
                fontSize: 24,
                fontWeight: 700,
                height: 72,
                justifyContent: "center",
                width: 72,
              }}
            >
              OTD
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 24, maxWidth: 900 }}>
            <div
              style={{
                color: "#0c1530",
                fontSize: 72,
                fontWeight: 800,
                letterSpacing: -3.5,
                lineHeight: 0.96,
              }}
            >
              AI car buying negotiation for clean out-the-door quotes.
            </div>
            <div style={{ color: "#42526b", fontSize: 30, lineHeight: 1.25 }}>
              Compare real totals, catch dealer add-ons, and keep approvals buyer-controlled.
            </div>
          </div>

          <div style={{ display: "flex", gap: 16 }}>
            {["Clean OTD", "Fee flags", "Masked contact", "Approval wall"].map((item) => (
              <div
                key={item}
                style={{
                  background: "#eaf6f8",
                  borderRadius: 999,
                  color: "#0c1530",
                  fontSize: 22,
                  fontWeight: 700,
                  padding: "14px 22px",
                }}
              >
                {item}
              </div>
            ))}
          </div>
        </div>
      </div>
    ),
    size,
  );
}
