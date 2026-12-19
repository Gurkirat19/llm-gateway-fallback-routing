/*!
  * Muse Ant Design Dashboard - v1.0.0 · Copyright 2021 Creative Tim
  * Licensed under MIT. Adapted from components/chart/LineChart.js:
  * same .linechart header + ApexCharts area chart; data is request latency.
*/
import ReactApexChart from "react-apexcharts";
import { Typography } from "antd";
import { MinusOutlined } from "@ant-design/icons";
import { lineChartOptions } from "./configs/lineChart";

export default function LineChart({ latencies }) {
  const { Title, Paragraph } = Typography;
  const data = latencies.length ? latencies.slice(-14) : [0];
  const categories = data.map((_, i) => `#${i + 1}`);
  const avg = latencies.length
    ? Math.round(latencies.reduce((a, b) => a + b, 0) / latencies.length)
    : 0;
  return (
    <>
      <div className="linechart">
        <div>
          <Title level={5}>Request Latency</Title>
          <Paragraph className="lastweek">
            average <span className="bnb2">{avg} ms</span>
          </Paragraph>
        </div>
        <div className="sales">
          <ul>
            <li>
              <MinusOutlined /> Latency
            </li>
          </ul>
        </div>
      </div>
      <ReactApexChart
        className="full-width"
        options={lineChartOptions(categories)}
        series={[{ name: "Latency", data }]}
        type="area"
        height={300}
        width="100%"
      />
    </>
  );
}
