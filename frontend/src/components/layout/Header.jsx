/*!
  =========================================================
  * Muse Ant Design Dashboard - v1.0.0
  =========================================================
  * Product Page: https://www.creative-tim.com/product/muse-ant-design-dashboard
  * Copyright 2021 Creative Tim (https://www.creative-tim.com)
  * Licensed under MIT (https://github.com/creativetimofficial/muse-ant-design-dashboard/blob/main/LICENSE.md)
  * Coded by Creative Tim
  =========================================================
  * Adapted for LLM Gateway: template Header.js breadcrumb/title/search/
  * bell-badge/settings-drawer pattern; settings drawer now holds the
  * Simulation/Live mode switch instead of sidenav colour pickers.
*/
import { useState } from "react";
import { Row, Col, Breadcrumb, Badge, Button, Input, Drawer, Typography, Radio } from "antd";
import { SearchOutlined, SettingOutlined } from "@ant-design/icons";

const bell = (
  <svg width="20" height="20" viewBox="0 0 20 20" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path
      d="M10 2C6.68632 2 4.00003 4.68629 4.00003 8V11.5858L3.29292 12.2929C3.00692 12.5789 2.92137 13.009 3.07615 13.3827C3.23093 13.7564 3.59557 14 4.00003 14H16C16.4045 14 16.7691 13.7564 16.9239 13.3827C17.0787 13.009 16.9931 12.5789 16.7071 12.2929L16 11.5858V8C16 4.68629 13.3137 2 10 2Z"
      fill="currentColor"
    />
    <path
      d="M10 18C8.34315 18 7 16.6569 7 15H13C13 16.6569 11.6569 18 10 18Z"
      fill="currentColor"
    />
  </svg>
);

export default function Header({ name, mode, onMode, fallbacks, search, onSearch, onPress }) {
  const { Title, Text } = Typography;
  const [visible, setVisible] = useState(false);
  const title = name.charAt(0).toUpperCase() + name.slice(1);
  return (
    <>
      <Row gutter={[24, 0]} align="middle">
        <Col span={24} md={8}>
          <Breadcrumb>
            <Breadcrumb.Item>Pages</Breadcrumb.Item>
            <Breadcrumb.Item style={{ textTransform: "capitalize" }}>{name}</Breadcrumb.Item>
          </Breadcrumb>
          <div className="ant-page-header-heading">
            <Title level={4} style={{ margin: 0 }}>{title}</Title>
          </div>
        </Col>
        <Col span={24} md={16} className="header-control">
          <Input
            className="header-search"
            placeholder="Filter providers…"
            prefix={<SearchOutlined />}
            value={search}
            onChange={(e) => onSearch(e.target.value)}
            maxLength={64}
          />
          <Badge count={fallbacks} size="small" title="Fallbacks this session">
            <Button type="text" className="header-bell" aria-label="Fallbacks">
              {bell}
            </Button>
          </Badge>
          <Button type="text" onClick={() => setVisible(true)} aria-label="Gateway settings">
            <SettingOutlined style={{ fontSize: 18 }} />
          </Button>
          <Button type="link" className="sidebar-toggler" onClick={onPress}>
            ☰
          </Button>
        </Col>
      </Row>
      <Drawer
        title="Gateway mode"
        placement="right"
        width={320}
        onClose={() => setVisible(false)}
        open={visible}
        className="settings-drawer"
      >
        <Text type="secondary">
          Simulation virtualises all four providers so failover is visible offline.
          Live API calls the real FastAPI backend with the demo team keys and
          marks unconfigured providers as skipped.
        </Text>
        <div style={{ marginTop: 20 }}>
          <Radio.Group value={mode} onChange={(e) => onMode(e.target.value)} buttonStyle="solid">
            <Radio.Button value="sim">Simulation</Radio.Button>
            <Radio.Button value="live">Live API</Radio.Button>
          </Radio.Group>
        </div>
        <p className="mode-note">
          {mode === "live"
            ? "LIVE API · real backend, real accounting."
            : "SIMULATION · offline-safe, mirrors backend logic."}
        </p>
      </Drawer>
    </>
  );
}
