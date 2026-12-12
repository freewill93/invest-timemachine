import { defineConfig } from "@apps-in-toss/web-framework/config";

export default defineConfig({
  // 앱인토스 콘솔에 등록한 appName과 정확히 같아야 업로드할 수 있어요.
  appName: "retire-fit",
  webView: {
    // 입력창 포커스/스크롤이 자연스럽게 동작하도록 기본값 유지
    overScrollMode: "content",
    // iOS 당겨서 새로고침은 계산 결과가 날아갈 수 있어 끔 (기본값 false)
    pullToRefreshEnabled: false,
  },
  permissions: [],
  webBundleDir: "dist",
});
