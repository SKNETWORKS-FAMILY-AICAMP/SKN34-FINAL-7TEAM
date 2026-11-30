import { createRoot } from 'react-dom/client';
import App from './App';
import './styles/base.css';

const root = document.getElementById('root');
if (!root) throw new Error('키오스크 화면을 초기화하지 못했어요.');
createRoot(root).render(<App/>);
