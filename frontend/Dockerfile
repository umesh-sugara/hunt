FROM node:20-alpine

WORKDIR /app

COPY package.json ./
RUN npm install --legacy-peer-deps

COPY . .

EXPOSE 3000
ENV NEXT_PUBLIC_API_BASE=http://localhost:8005
CMD ["npm", "run", "dev"]
