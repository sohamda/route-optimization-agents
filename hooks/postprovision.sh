#!/bin/bash
set -e

echo "=== Post-provisioning setup ==="

# Load environment variables from azd
echo "Loading azd environment variables..."
while IFS='=' read -r key value; do
    value=$(echo "$value" | sed 's/^"//' | sed 's/"$//')
    export "$key=$value"
done <<EOF
$(azd env get-values)
EOF

echo ""
echo "=== Deployment Summary ==="
echo "Resource Group:    $AZURE_RESOURCE_GROUP"
echo "OpenAI Endpoint:   $AZURE_OPENAI_ENDPOINT"
echo "OpenAI Deployment: $AZURE_OPENAI_DEPLOYMENT"
echo "Function App:      $AZURE_FUNCTION_NAME"
echo "Function URI:      $AZURE_FUNCTION_URI"
echo "AI Hub:            $AZURE_AI_HUB_NAME"
echo "AI Project:        $AZURE_AI_PROJECT_NAME"
echo ""
echo "=== API Endpoints ==="
echo "Health Check:      $AZURE_FUNCTION_URI/api/health"
echo "Optimize Routes:   $AZURE_FUNCTION_URI/api/optimize-routes"
echo "Get Drivers:       $AZURE_FUNCTION_URI/api/drivers"
echo "Get Route:         $AZURE_FUNCTION_URI/api/routes/{driver_id}"
echo ""
echo "=== Test Command ==="
echo "curl -X POST $AZURE_FUNCTION_URI/api/optimize-routes \\"
echo "  -H 'Content-Type: application/json' \\"
echo "  -d '{\"driver_id\": \"D001\", \"reason\": \"called in sick\"}'"
echo ""
echo "Post-provisioning complete!"
