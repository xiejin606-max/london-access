"""Container entry point. TLS is terminated by the hosting platform."""
import os

import uvicorn

if __name__ == '__main__':
    uvicorn.run('london_nav.app:app', host='0.0.0.0', port=int(os.environ.get('PORT', '8080')),
                workers=1, proxy_headers=False, access_log=False)
