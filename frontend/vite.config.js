import {defineConfig, loadEnv} from 'vite';

export default defineConfig(({command, mode, isPreview}) => {
 let credentials = null;
 if (command === 'serve' && mode === 'development' && !isPreview) {
  const env = loadEnv(mode, process.cwd(), ['VITE_DEMO_MODE', 'SMARTRESOLVE_DEMO_']);
  if (env.VITE_DEMO_MODE === 'true') {
   credentials = {
    user: {email: env.SMARTRESOLVE_DEMO_USER_EMAIL, password: env.SMARTRESOLVE_DEMO_USER_PASSWORD},
    operations: {email: env.SMARTRESOLVE_DEMO_TECH_EMAIL, password: env.SMARTRESOLVE_DEMO_TECH_PASSWORD},
   };
   if (Object.values(credentials).some(({email, password}) => !email || !password)) credentials = null;
  }
 }
 return {define: {__PRESENTATION_LOGIN__: JSON.stringify(credentials)}};
});
