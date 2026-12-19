/*!
  * Muse Ant Design Dashboard - v1.0.0 · Copyright 2021 Creative Tim
  * Licensed under MIT. Adapted from components/chart/EChart.js:
  * same bar chart + .chart-vistior summary row; data is spend by provider.
*/
import ReactApexChart from "react-apexcharts";
import { Row, Col, Typography } from "antd";
import { eChartOptions } from "./configs/eChart";

export default function EChart({ providers, costByProvider, requests, fallbacks, totalSpent, money }) {
  const { Title, Paragraph } = Typography;
  const items = [
    { Title: String(requests), user: "Requests" },
    { Title: String(fallbacks), user: "Fallbacks" },
    { Title: money(totalSpent), user: "Spent" },
    { Title: String(providers.length), user: "Providers" },
  ];
  return (
    <>
      <div id="chart">
        <ReactApexChart
          className="bar-chart"
          options={eChartOptions(providers.map((p) => p.name))}
          series={[
            {
              name: "Spend USD",
              data: providers.map((p) => Number((costByProvider[p.name] || 0).toFixed(6))),
            },
          ]}
          type="bar"
          height={220}
        />
      </div>
      <div className="chart-vistior">
        <Title level={5}>Spend by Provider</Title>
        <Paragraph className="lastweek">
          accounted per request <span className="bnb2">SQLite log</span>
        </Paragraph>
        <Row gutter>
          {items.map((v, index) => (
            <Col xs={6} xl={6} sm={6} md={6} key={index}>
              <div className="chart-visitor-count">
                <Title level={4}>{v.Title}</Title>
                <span>{v.user}</span>
              </div>
            </Col>
          ))}
        </Row>
      </div>
    </>
  );
}
