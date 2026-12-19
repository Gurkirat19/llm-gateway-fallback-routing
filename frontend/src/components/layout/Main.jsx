/*!
  =========================================================
  * Muse Ant Design Dashboard - v1.0.0
  =========================================================
  * Product Page: https://www.creative-tim.com/product/muse-ant-design-dashboard
  * Copyright 2021 Creative Tim (https://www.creative-tim.com)
  * Licensed under MIT (https://github.com/creativetimofficial/muse-ant-design-dashboard/blob/main/LICENSE.md)
  * Coded by Creative Tim
  =========================================================
  * Adapted: template Main.js shell (Drawer + Sider + Header + Content +
  * Footer). Router pathname replaced with view state; sidenav colour
  * fixed to the gateway lime; dark sider.
*/
import { useState } from "react";
import { Layout, Drawer } from "antd";
import Sidenav from "./Sidenav";
import Header from "./Header";
import Footer from "./Footer";

const { Header: AntHeader, Content, Sider } = Layout;
export const SIDENAV_COLOR = "#c9f31d";

export default function Main({ children, view, onView, mode, onMode, fallbacks, search, onSearch }) {
  const [visible, setVisible] = useState(false);
  const sidenav = (
    <Sidenav
      color={SIDENAV_COLOR}
      view={view}
      onView={(v) => {
        onView(v);
        setVisible(false);
      }}
    />
  );
  return (
    <Layout className="layout-dashboard">
      <Drawer
        title={false}
        placement="left"
        closable={false}
        onClose={() => setVisible(false)}
        open={visible}
        width={250}
        className="drawer-sidebar"
      >
        <Layout className="layout-dashboard">
          <Sider trigger={null} width={250} theme="dark" className="sider-primary ant-layout-sider-primary">
            {sidenav}
          </Sider>
        </Layout>
      </Drawer>
      <Sider
        breakpoint="lg"
        collapsedWidth="0"
        trigger={null}
        width={250}
        theme="dark"
        className="sider-primary ant-layout-sider-primary"
      >
        {sidenav}
      </Sider>
      <Layout>
        <AntHeader>
          <Header
            onPress={() => setVisible(!visible)}
            name={view}
            mode={mode}
            onMode={onMode}
            fallbacks={fallbacks}
            search={search}
            onSearch={onSearch}
          />
        </AntHeader>
        <Content className="content-ant">{children}</Content>
        <Footer />
      </Layout>
    </Layout>
  );
}
