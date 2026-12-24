package com.cretas.aims.service.scale.sim;

import com.cretas.aims.dto.scale.ScaleDataParseResult;
import com.cretas.aims.service.impl.ScaleProtocolAdapterServiceImpl;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.HexFormat;

import static org.assertj.core.api.Assertions.assertThat;

class ScaleSeedConformanceContractTest {

    private static final String KELI_SAMPLE_HEX = "2B303031323430206B6720530D0A";      // 种子 sample_data_hex
    private static final String YAOHUA_SAMPLE_HEX = "7777303132352E34306B670D0A"; // ww0125.40kg\r\n (A12 manual)

    private ScaleDataParseResult parseWithSeed(String code, String protocolId, String hex) {
        var config = ScaleSimSupport.config(code, ScaleSimSupport.seedFrameFormat(protocolId));
        config.setId(protocolId);
        ScaleProtocolAdapterServiceImpl a = ScaleSimSupport.adapter(config);
        return a.parseScaleDataByCode(code, HexFormat.of().parseHex(hex));
    }

    @Test
    void keliSeedReadsItsOwnSampleFrame() {
        // 种子 stable 下标原先写成 10 (指到空格, S 在 11), 样例帧读不出来; 已把种子改成 11 / frameLength 14。
        ScaleDataParseResult r = parseWithSeed("KELI_D2008_ASCII", "proto-keli-d2008-ascii", KELI_SAMPLE_HEX);
        assertThat(r.getSuccess()).as("柯力种子必须能读自己的样例帧: %s", r.getErrorMessage()).isTrue();
        assertThat(r.getWeight()).isEqualByComparingTo(new BigDecimal("124.0"));
        assertThat(r.getUnit()).isEqualTo("kg");
        assertThat(r.getStable()).isTrue();

    }

    @Test
    void yaohuaBuiltinReadsManualContinuousGrossFrame() {
        ScaleDataParseResult r = parseWithSeed("YAOHUA_XK3190_ASCII", "proto-yaohua-xk3190-ascii", YAOHUA_SAMPLE_HEX);
        assertThat(r.getSuccess()).as(r.getErrorMessage()).isTrue();
        assertThat(r.getWeight()).isEqualByComparingTo(new BigDecimal("125.40"));
        assertThat(r.getUnit()).isEqualTo("kg");
        assertThat(r.getStable()).isNull(); // A12 continuous output has no stable flag.
        assertThat(parseWithSeed("YAOHUA_XK3190_ASCII", "proto-yaohua-xk3190-ascii",
                "7777203132352E34306B670D0A").getSuccess()).isFalse();
    }

    @Test
    void toledoBuiltinReadsManualMtContinuousFrameAndRejectsBadChecksum() {
        var config = ScaleSimSupport.config("TOLEDO_IND570_ASCII", ScaleSimSupport.seedFrameFormat("proto-toledo-ind570"));
        config.setId("proto-toledo-ind570");
        ScaleProtocolAdapterServiceImpl a = ScaleSimSupport.adapter(config);
        byte[] stxFrame = new byte[]{0x02, 0x2c, 0x30, 0x20, '0', '0', '1', '2', '3', '4',
                '0', '0', '0', '0', '0', '0', 0x0D};
        ScaleDataParseResult r = a.parseScaleDataByCode("TOLEDO_IND570_ASCII", stxFrame);
        assertThat(r.getSuccess()).as(r.getErrorMessage()).isTrue();
        assertThat(r.getWeight()).isEqualByComparingTo(new BigDecimal("12.34"));
        assertThat(r.getUnit()).isEqualTo("kg");
        assertThat(r.getStable()).isTrue();

        String[] expected = {"123400","12340","1234","123.4","12.34","1.234","0.1234","0.01234"};
        for (int n = 0; n < expected.length; n++) {
            byte[] frame = stxFrame.clone();
            frame[1] = (byte) (0x28 | n);
            assertThat(a.parseScaleDataByCode("TOLEDO_IND570_ASCII", frame).getWeight())
                    .isEqualByComparingTo(new BigDecimal(expected[n]));
        }
        byte[] badChecksum = java.util.Arrays.copyOf(stxFrame, 18);
        badChecksum[17] = 0x2B;
        var checked = a.parseScaleDataByCode("TOLEDO_IND570_ASCII", badChecksum);
        assertThat(checked.getSuccess()).isTrue();
        assertThat(checked.getChecksumValid()).isTrue();
        assertThat(r.getChecksumValid()).isNull();
        badChecksum[17] = 0x01;
        assertThat(a.parseScaleDataByCode("TOLEDO_IND570_ASCII", badChecksum).getSuccess()).isFalse();
    }

    @Test
    void tareOnlyIsNeverAWeighingAndLegacyDemoKeepsItsOwnStatus() {
        String code = "YAOHUA_XK3190_ASCII", id = "proto-yaohua-xk3190-ascii";
        var tare = parseWithSeed(code, id, "7774" + YAOHUA_SAMPLE_HEX.substring(4));
        assertThat(tare.getWeight()).isNull();
        assertThat(tare.getTareWeight()).isEqualByComparingTo("125.40");
        var demo = parseWithSeed(code, id, "3D2B30303132352E3430206B6720530D0A");
        assertThat(demo.getWeight()).isEqualByComparingTo("125.40");
        assertThat(demo.getStable()).isTrue();
        assertThat(parseWithSeed(code, id, "3D2B30303132352E3432206B67204D0D0A").getStable()).isFalse();
    }

    @Test
    void legacyNullFlagsAreAllowedOnlyThroughScopedDryRun() {
        var config = ScaleSimSupport.config("YAOHUA_XK3190_ASCII", ScaleSimSupport.seedFrameFormat("proto-yaohua-xk3190-ascii"));
        config.setId("proto-yaohua-xk3190-ascii");
        config.setIsActive(null);
        config.setIsVerified(null);
        config.setIsBuiltin(null);
        var a = ScaleSimSupport.adapter(config);

        assertThat(a.dryRunParse("F006", "proto-yaohua-xk3190-ascii", YAOHUA_SAMPLE_HEX).getSuccess()).isTrue();
        assertThat(a.dryRunParse("F006", "other-id", YAOHUA_SAMPLE_HEX).getErrorCode()).isEqualTo("PROTOCOL_NOT_FOUND");

        config.setIsActive(false);
        assertThat(a.dryRunParse("F006", "proto-yaohua-xk3190-ascii", YAOHUA_SAMPLE_HEX).getErrorCode())
                .isEqualTo("PROTOCOL_NOT_FOUND");
    }

    @Test
    void sameCodeWithCustomFrameDoesNotUseBuiltinRepair() {
        var config = ScaleSimSupport.config("YAOHUA_XK3190_ASCII", "{}");
        config.setId("proto-yaohua-xk3190-ascii");
        var a = ScaleSimSupport.adapter(config);
        var result = a.parseScaleDataByCode("YAOHUA_XK3190_ASCII", HexFormat.of().parseHex(YAOHUA_SAMPLE_HEX));
        assertThat(result.getSuccess()).isFalse();
        assertThat(result.getWeight()).isNull();
    }
}
