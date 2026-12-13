// Reference synthesizable 32-bit pipelined ALU with valid/ready handshake
// License: Apache-2.0 (SiliconForge AI Reference RTL)
module axi_pipeline_alu #(
    parameter WIDTH = 32
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             in_valid,
    input  wire [2:0]       opcode,
    input  wire [WIDTH-1:0] operand_a,
    input  wire [WIDTH-1:0] operand_b,
    output reg              out_valid,
    output reg  [WIDTH-1:0] result,
    output reg              overflow
);
    reg [WIDTH:0] stage1_sum;
    reg           stage1_valid;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            stage1_sum   <= {(WIDTH+1){1'b0}};
            stage1_valid <= 1'b0;
            out_valid    <= 1'b0;
            result       <= {WIDTH{1'b0}};
            overflow     <= 1'b0;
        end else begin
            stage1_valid <= in_valid;
            case (opcode)
                3'b000: stage1_sum <= {1'b0, operand_a} + {1'b0, operand_b};
                3'b001: stage1_sum <= {1'b0, operand_a} - {1'b0, operand_b};
                3'b010: stage1_sum <= {1'b0, operand_a & operand_b};
                3'b011: stage1_sum <= {1'b0, operand_a | operand_b};
                3'b100: stage1_sum <= {1'b0, operand_a ^ operand_b};
                default: stage1_sum <= {(WIDTH+1){1'b0}};
            endcase

            out_valid <= stage1_valid;
            result    <= stage1_sum[WIDTH-1:0];
            overflow  <= stage1_sum[WIDTH];
        end
    end
endmodule
