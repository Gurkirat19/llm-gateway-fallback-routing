import React from "react";
import { createRoot } from "react-dom/client";
import { ConfigProvider, theme } from "antd";
import App from "./App";
// Template stylesheets copied verbatim from Muse Ant Design Dashboard,
// then the dark adaptation layer on top.
import "./assets/styles/main.css";
import "./assets/styles/responsive.css";
import "./assets/styles/dark.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ConfigProvider
      theme={{
        algorithm: theme.darkAlgorithm,
        token: {
          colorPrimary: "#c9f31d",
          colorBgBase: "#0b0e07",
          colorBgContainer: "#141810",
          colorBgElevated: "#1a1f14",
          colorBorder: "rgba(238,243,220,.14)",
          colorText: "#eef3dc",
          colorTextSecondary: "#9aa487",
          borderRadius: 12,
          fontFamily: "'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif",
        },
      }}
    >
      <App />
    </ConfigProvider>
  </React.StrictMode>
);
