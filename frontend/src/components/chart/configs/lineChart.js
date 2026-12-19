// Adapted from Muse Ant Design Dashboard components/chart/configs/lineChart.js
// (Creative Tim, MIT): same area-chart option shape, dark palette, and the
// series/categories are now built from live gateway latency history.
export function lineChartOptions(categories) {
  return {
    chart: {
      width: "100%",
      height: 350,
      type: "area",
      toolbar: { show: false },
      foreColor: "#9aa487",
      background: "transparent",
      animations: { enabled: true },
    },
    legend: { show: false },
    dataLabels: { enabled: false },
    stroke: { curve: "smooth", width: 2 },
    colors: ["#c9f31d", "#57e6c9"],
    fill: { type: "gradient", gradient: { opacityFrom: 0.35, opacityTo: 0.02 } },
    grid: { borderColor: "rgba(238,243,220,.12)" },
    yaxis: {
      labels: { style: { fontSize: "12px", fontWeight: 600, colors: ["#9aa487"] } },
      title: { text: "ms", style: { color: "#9aa487" } },
    },
    xaxis: {
      labels: { style: { fontSize: "12px", fontWeight: 600, colors: "#9aa487" } },
      categories,
    },
    tooltip: { theme: "dark", y: { formatter: (val) => `${val} ms` } },
  };
}
