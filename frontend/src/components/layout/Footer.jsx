/*!
  =========================================================
  * Muse Ant Design Dashboard - v1.0.0
  =========================================================
  * Product Page: https://www.creative-tim.com/product/muse-ant-design-dashboard
  * Copyright 2021 Creative Tim (https://www.creative-tim.com)
  * Licensed under MIT (https://github.com/creativetimofficial/muse-ant-design-dashboard/blob/main/LICENSE.md)
  * Coded by Creative Tim
  =========================================================
  * Adapted: template Footer.js structure, gateway copy + attribution.
*/
import { Layout, Row, Col } from "antd";
import { HeartFilled } from "@ant-design/icons";

export default function Footer() {
  const { Footer: AntFooter } = Layout;
  return (
    <AntFooter>
      <Row className="just">
        <Col xs={24} md={14} lg={14}>
          <div className="copyright">
            LLM Gateway with Fallback Routing · FastAPI + SQLite · dashboard built
            with <HeartFilled /> on the Muse Ant Design template by{" "}
            <a
              href="https://www.creative-tim.com/product/muse-ant-design-dashboard"
              className="font-weight-bold"
              target="_blank"
              rel="noreferrer"
            >
              Creative Tim
            </a>{" "}
            (MIT)
          </div>
        </Col>
        <Col xs={24} md={10} lg={10}>
          <div className="footer-menu">
            <ul>
              <li className="nav-item">
                <a href="/docs" className="nav-link text-muted" target="_blank" rel="noreferrer">
                  API Docs
                </a>
              </li>
              <li className="nav-item">
                <a href="/health" className="nav-link text-muted" target="_blank" rel="noreferrer">
                  Health
                </a>
              </li>
              <li className="nav-item">
                <a href="/metrics" className="nav-link pe-0 text-muted" target="_blank" rel="noreferrer">
                  Metrics
                </a>
              </li>
            </ul>
          </div>
        </Col>
      </Row>
    </AntFooter>
  );
}
