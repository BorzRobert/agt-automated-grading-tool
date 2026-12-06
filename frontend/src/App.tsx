import React from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { ResultsPage } from "./components/ResultsPage";
import { TemplateGenerator } from "./components/TemplateGenerator";
import { TutorialPage } from "./components/TutorialPage";
import { UploadForm } from "./components/UploadForm";
import { ResultsProvider } from "./results/ResultsProvider";
import "./App.css";

const App: React.FC = () => {
  return (
    <ResultsProvider>
      <AppLayout>
        <Routes>
          <Route
            path="/"
            element={<UploadForm />}
          />
          <Route path="/template" element={<TemplateGenerator />} />
          <Route path="/results" element={<ResultsPage />} />
          <Route path="/guide" element={<TutorialPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppLayout>
    </ResultsProvider>
  );
};

export default App;
