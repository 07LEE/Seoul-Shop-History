# Seoul Shop History

A map of how Seoul's restaurant districts rose and fell over 30 years, built from about 690,000 restaurant license records. LLMs can query the same figures through MCP tools.

## Features

- Story: Seoul's restaurant trends in 7 slides (more closings than openings since 2024, the COVID years, neighborhoods that grew and declined)
- Explore map: openings, closings, net change, 3-year survival and district stage by hexagon cell (H3) and commercial district
- Place search, two-place comparison, business mix over time, and the shop history of a single lot
- MCP: the same service functions as the screens, exposed as LLM tools

## Tech stack

- Frontend: React, TypeScript, Vite, shadcn/ui, Tailwind CSS, MapLibre GL
- Backend: FastAPI, SQLAlchemy, MCP Python SDK
- Database: PostgreSQL, PostGIS, H3
- Runtime: Docker Compose
