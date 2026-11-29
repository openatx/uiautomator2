package com.github.uiautomator2.stub;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.googlecode.jsonrpc4j.JsonRpcServer;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

import fi.iki.elonen.NanoHTTPD;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * Requests are served over an in-process socket, so the device side server can
 * be exercised on a plain JVM.
 */
public class AutomatorHttpServerTest {

    public interface EchoService {
        String echo(String text);
    }

    public static class EchoServiceImpl implements EchoService {
        @Override
        public String echo(String text) {
            return text;
        }
    }

    private String originalTmpdir;
    private File blocker;
    private AutomatorHttpServer server;

    @Before
    public void setUp() throws IOException {
        // Make java.io.tmpdir unusable: its parent is a regular file, so the
        // directory can never be created. NanoHTTPD falls back to a temp file
        // for bodies >= 1KB; that path used to kill the session thread.
        blocker = File.createTempFile("u2-tmpdir-", ".blocker");
        originalTmpdir = System.getProperty("java.io.tmpdir");
        System.setProperty("java.io.tmpdir", new File(blocker, "unusable").getAbsolutePath());

        JsonRpcServer rpc = new JsonRpcServer(new ObjectMapper(), new EchoServiceImpl(), EchoService.class);
        server = new AutomatorHttpServer(0);
        server.route("/jsonrpc/0", rpc);
        server.start(NanoHTTPD.SOCKET_READ_TIMEOUT, false);
    }

    @After
    public void tearDown() {
        if (server != null) {
            server.stop();
        }
        if (originalTmpdir != null) {
            System.setProperty("java.io.tmpdir", originalTmpdir);
        }
        if (blocker != null) {
            blocker.delete();
        }
    }

    @Test
    public void longPostBodyDoesNotNeedTmpdir() throws IOException {
        // 304+ characters, the set_text payload reported in issue #1037. JSON
        // escaping turns every CJK character into six bytes, so the body is
        // larger than NanoHTTPD's 1KB in-memory limit.
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < 9; i++) {
            text.append("uiautomator2 是一个基于UIAutomator的自动化测试框架。");
        }
        String payload = "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"echo\",\"params\":[\""
                + jsonEscape(text.toString()) + "\"]}";
        assertTrue("test payload must cross NanoHTTPD's 1KB in-memory limit",
                payload.getBytes(StandardCharsets.UTF_8).length >= 1024);

        String response = post(server.getListeningPort(), payload);

        assertFalse("server closed the connection without a response", response.isEmpty());
        assertTrue(response, response.startsWith("HTTP/1.1 200"));
        assertEquals(text.toString(), lastResult(response));
    }

    @Test
    public void shortPostBodyStillWorks() throws IOException {
        String response = post(server.getListeningPort(),
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"echo\",\"params\":[\"hello\"]}");

        assertTrue(response, response.startsWith("HTTP/1.1 200"));
        assertEquals("hello", lastResult(response));
    }

    private String post(int port, String body) throws IOException {
        byte[] data = body.getBytes(StandardCharsets.UTF_8);
        Socket socket = new Socket("127.0.0.1", port);
        try {
            socket.setSoTimeout(5000);
            OutputStream out = socket.getOutputStream();
            out.write(("POST /jsonrpc/0 HTTP/1.1\r\n"
                    + "Host: 127.0.0.1\r\n"
                    + "Content-Type: application/json\r\n"
                    + "Content-Length: " + data.length + "\r\n"
                    + "Connection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
            out.write(data);
            out.flush();

            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            InputStream in = socket.getInputStream();
            byte[] chunk = new byte[4096];
            int read;
            while ((read = in.read(chunk)) != -1) {
                buffer.write(chunk, 0, read);
            }
            return new String(buffer.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            socket.close();
        }
    }

    /**
     * The response uses Jackson's default escaping, so decode just the result.
     */
    private String lastResult(String response) throws IOException {
        String body = response.substring(response.indexOf("\r\n\r\n") + 4);
        ObjectMapper mapper = new ObjectMapper();
        return mapper.readTree(body).get("result").asText();
    }

    private String jsonEscape(String value) {
        StringBuilder out = new StringBuilder();
        for (char c : value.toCharArray()) {
            if (c < 0x80) {
                out.append(c);
            } else {
                out.append(String.format("\\u%04x", (int) c));
            }
        }
        return out.toString();
    }
}
