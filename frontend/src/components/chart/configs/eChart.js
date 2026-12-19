// Adapted from Muse Ant Design Dashboard components/chart/configs/eChart.js
// (Creative Tim, MIT): bar-chart option shape, dark palette; series is now
// per-provider spend from gateway accounting.
export function eChartOptions(categories) {
  return {
    chart: {
      width: "100%",
      height: 220,
      type: "bar",
      toolbar: { show: false },
      foreColor: "#9aa487",
      background: "transparent",
    },
    legend: { show: false },
    dataLabels: { enabled: false },
    colors: ["#c9f31d"],
    plotOptions: { bar: { borderRadius: 6, columnWidth: "45%" } },
    grid: { borderColor: "rgba(238,243,220,.12)" },
    yaxis: {
      labels: {
        style: { fontSize: "12px", fontWeight: 600, colors: ["#9aa487"] },
        formatter: (v) => `$${Number(v).toFixed(4)}`,
      },
    },
    xaxis: {
      labels: { style: { fontSize: "12px", fontWeight: 600, colors: "#9aa487" } },
      categories,
    },
    tooltip: { theme: "dark", y: { formatter: (val) => `$${Number(val).toFixed(6)}` } },
  };
}
